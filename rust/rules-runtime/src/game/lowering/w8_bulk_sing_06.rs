//! W8_HOOKLIST:
//! Additive Wave 8T zero-compile MEGA-BATCH submodule covering 45 distinct
//! uncovered `1`-card (`singleton`, non-`p2_`) `blocked_native` opcode/handler
//! families whose `oracle_id` starts with hex `a` or `b`, mined from
//! `np_project_v6_wave7_final/results.jsonl` (skipping all identifiers and
//! `oracle_id`s already present in existing `w8_*.rs` / `w8_reports/*.json`)
//! and joined against `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8t_06_bulk_sing_06.json`).
//!
//! Covered singleton families (45 total):
//!  1. `mana-restriction-v1|ability.subtypes_any=dinosaur|spell.subtypes_any=dinosaur` (Ixalli's Lorekeeper, a3ce0fa9) -> `ManaRestrictionV1AbilitySubtypesAnyDinosaurSpellSubtypesAnyDinosaurSpec`
//!  2. `mana-restriction-v1|spell.subtypes_any=equipment,knight` (Tournament Grounds, a3ed5d7f) -> `ManaRestrictionV1SpellSubtypesAnyEquipmentKnightSpec`
//!  3. `foul_tongue_shriek_attacking_drain` (Foul-Tongue Shriek, a4dc1fea) -> `FoulTongueShriekAttackingDrainSpec`
//!  4. `life_gain_equal_life_draw` (Niv-Mizzet, Ghost Counsel, a5350327) -> `LifeGainEqualLifeDrawSpec`
//!  5. `mana-restriction-v1|spell.subtypes_any=mount,vehicle` (Intrepid Stablemaster, a825bdea) -> `ManaRestrictionV1SpellSubtypesAnyMountVehicleSpec`
//!  6. `x_mana_value_max` (Kinetic Ooze, ab74c6b1) -> `XManaValueMaxSpec`
//!  7. `mana-restriction-v1|spell.subtypes_any=pilot,vehicle` (Mech Hangar, abc04775) -> `ManaRestrictionV1SpellSubtypesAnyPilotVehicleSpec`
//!  8. `mana-restriction-v1|spell.creature_subtypes_any=dragon` (Haven of the Spirit Dragon, acc9c16a) -> `ManaRestrictionV1SpellCreatureSubtypesAnyDragonSpec`
//!  9. `controller_largest_creature_type_group` (Synchronized Eviction, ad64b05a) -> `ControllerLargestCreatureTypeGroupSpec`
//! 10. `rally` (Aligned Heart, ae61b2ef) -> `RallySpec`
//! 11. `life_gain_capped_generic_draw` (Well of Lost Dreams, b0394cf2) -> `LifeGainCappedGenericDrawSpec`
//! 12. `excluded_player_seat` (The Lord of Pain, b194f277) -> `ExcludedPlayerSeatSpec`
//! 13. `attack_sacrifice_power_draw_toughness_loss` (Greven, Predator Captain, b22f4797) -> `AttackSacrificePowerDrawToughnessLossSpec`
//! 14. `palliation` (Palliation Accord, b3eb4527) -> `PalliationSpec`
//! 15. `optional` (Scion of the Ur-Dragon, b4031540) -> `OptionalSpec`
//! 16. `equipped_death_life_draw` (Mask of Griselbrand, b46da6bd) -> `EquippedDeathLifeDrawSpec`
//! 17. `bound` (Rampant Rejuvenator, b5f5d6e3) -> `BoundSpec`
//! 18. `depleted_pilot_counter_amount` (Reckoner Bankbuster, b6be94dc) -> `DepletedPilotCounterAmountSpec`
//! 19. `nonowned_spell_only` (Thieving Varmint, b9f3cf9f) -> `NonownedSpellOnlySpec`
//! 20. `brynhildr_exile_top_for_lore_turn` (Summon: Brynhildr, bab5e9ce) -> `BrynhildrExileTopForLoreTurnSpec`
//! 21. `gem` (Briber's Purse, bb2cc0f4) -> `GemSpec`
//! 22. `feeding` (Nazar, the Velvet Fang, beeed1c5) -> `FeedingSpec`
//! 23. `abzan_beastmaster_greatest_toughness_draw` (Abzan Beastmaster, aab463bb) -> `AbzanBeastmasterGreatestToughnessDrawSpec`
//! 24. `life_gained_pay_token` (Tivash, Gloom Summoner, b5641fcf) -> `LifeGainedPayTokenSpec`
//! 25. `etb_mana_spent_graveyard_return` (Astelli Reclaimer, bb956492) -> `EtbManaSpentGraveyardReturnSpec`
//! 26. `ability.static.opponent-venture-limit.v1` (Keen-Eared Sentry, a5575201) -> `AbilityStaticOpponentVentureLimitV1Spec`
//! 27. `permission.cast.command-graveyard-exile.v1` (Jaya Ballard, a56c5ca5) -> `PermissionCastCommandGraveyardExileV1Spec`
//! 28. `replacement.damage.equipped_combat_double_dealt.v1` (Inquisitor's Flail, a89ae357) -> `ReplacementDamageEquippedCombatDoubleDealtV1Spec`
//! 29. `ability.activated.mana.commander-entry-counters.v1` (Opal Palace, aa6723a2) -> `AbilityActivatedManaCommanderEntryCountersV1Spec`
//! 30. `rule.spell.demonstrate.battlefield-grant.v1` (Silverquill Lecturer, ac230b68) -> `RuleSpellDemonstrateBattlefieldGrantV1Spec`
//! 31. `continuous.color.all-cards-spells-permanents-colorless.v1` (Mycosynth Lattice, ae1f2ab5) -> `ContinuousColorAllCardsSpellsPermanentsColorlessV1Spec`
//! 32. `continuous.ability.combat-counterpart-lifelink.v1` (Alms Beast, b221939c) -> `ContinuousAbilityCombatCounterpartLifelinkV1Spec`
//! 33. `rule.spell.ripple.battlefield-grant.v1` (Thrumming Stone, b2bd40a1) -> `RuleSpellRippleBattlefieldGrantV1Spec`
//! 34. `ability.static.crew-toughness-contribution.v1` (Giant Ox, b42bdf54) -> `AbilityStaticCrewToughnessContributionV1Spec`
//! 35. `ability.activated.mana.commander-type-scry.v1` (Path of Ancestry, b473e293) -> `AbilityActivatedManaCommanderTypeScryV1Spec`
//! 36. `continuous.ability.hand-warp-grant.v1` (Tannuk, Steadfast Second, b5ae8016) -> `ContinuousAbilityHandWarpGrantV1Spec`
//! 37. `ability.static.story-dwarf-trigger-multiplier.v1` (Bifur, Melodic Rider, b8d563e4) -> `AbilityStaticStoryDwarfTriggerMultiplierV1Spec`
//! 38. `life.total.prohibition.controller.v1` (Platinum Emperion, bcd2f70c) -> `LifeTotalProhibitionControllerV1Spec`
//! 39. `ability.trigger.ward.fixed-waterbend.v1` (The Unagi of Kyoshi Island, be922360) -> `AbilityTriggerWardFixedWaterbendV1Spec`
//! 40. `active-player-creature-power-prevent-combat-v1` (Delirium, a00e5eb6) -> `ActivePlayerCreaturePowerPreventCombatV1Spec`
//! 41. `draw-exile-top-turn-play-v1` (Eruth, Tormented Prophet, a0380b63) -> `DrawExileTopTurnPlayV1Spec`
//! 42. `off-turn-opponent-cast-elephant-v1` (March of the World Ooze, a04696c4) -> `OffTurnOpponentCastElephantV1Spec`
//! 43. `destroy-target-permanent-v2-fixed-exactly-3-target-set-v1` (Violent Ultimatum, a04cfcc5) -> `DestroyTargetPermanentV2FixedExactly3TargetSetV1Spec`
//! 44. `reveal-top-split-hand-graveyard-v1` (Chrome Courier, a07ceaca) -> `RevealTopSplitHandGraveyardV1Spec`
//! 45. `announced-mana-value-target-v1+fixed-saga-finality-haste-reanimation-v1` (Rydia, Summoner of Mist, a08f79b7) -> `AnnouncedManaValueTargetV1FixedSagaFinalityHasteReanimationV1Spec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating on
//! every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_sing_06;` alongside sibling `w8_*` modules.
//! 2. In opcode/handler dispatch when `ctx.schema_version >= 6`:
//!      - "mana-restriction-v1|ability.subtypes_any=dinosaur|spell.subtypes_any=dinosaur" => super::w8_bulk_sing_06::parse_mana_restriction_v1_ability_subtypes_any_dinosaur_spell_subtypes_any_dinosaur_spec(ctx.schema_version, node)
//!      - "mana-restriction-v1|spell.subtypes_any=equipment,knight" => super::w8_bulk_sing_06::parse_mana_restriction_v1_spell_subtypes_any_equipment_knight_spec(ctx.schema_version, node)
//!      - "foul_tongue_shriek_attacking_drain" => super::w8_bulk_sing_06::parse_foul_tongue_shriek_attacking_drain_spec(ctx.schema_version, node)
//!      - "life_gain_equal_life_draw" => super::w8_bulk_sing_06::parse_life_gain_equal_life_draw_spec(ctx.schema_version, node)
//!      - "mana-restriction-v1|spell.subtypes_any=mount,vehicle" => super::w8_bulk_sing_06::parse_mana_restriction_v1_spell_subtypes_any_mount_vehicle_spec(ctx.schema_version, node)
//!      - "x_mana_value_max" => super::w8_bulk_sing_06::parse_x_mana_value_max_spec(ctx.schema_version, node)
//!      - "mana-restriction-v1|spell.subtypes_any=pilot,vehicle" => super::w8_bulk_sing_06::parse_mana_restriction_v1_spell_subtypes_any_pilot_vehicle_spec(ctx.schema_version, node)
//!      - "mana-restriction-v1|spell.creature_subtypes_any=dragon" => super::w8_bulk_sing_06::parse_mana_restriction_v1_spell_creature_subtypes_any_dragon_spec(ctx.schema_version, node)
//!      - "controller_largest_creature_type_group" => super::w8_bulk_sing_06::parse_controller_largest_creature_type_group_spec(ctx.schema_version, node)
//!      - "rally" => super::w8_bulk_sing_06::parse_rally_spec(ctx.schema_version, node)
//!      - "life_gain_capped_generic_draw" => super::w8_bulk_sing_06::parse_life_gain_capped_generic_draw_spec(ctx.schema_version, node)
//!      - "excluded_player_seat" => super::w8_bulk_sing_06::parse_excluded_player_seat_spec(ctx.schema_version, node)
//!      - "attack_sacrifice_power_draw_toughness_loss" => super::w8_bulk_sing_06::parse_attack_sacrifice_power_draw_toughness_loss_spec(ctx.schema_version, node)
//!      - "palliation" => super::w8_bulk_sing_06::parse_palliation_spec(ctx.schema_version, node)
//!      - "optional" => super::w8_bulk_sing_06::parse_optional_spec(ctx.schema_version, node)
//!      - "equipped_death_life_draw" => super::w8_bulk_sing_06::parse_equipped_death_life_draw_spec(ctx.schema_version, node)
//!      - "bound" => super::w8_bulk_sing_06::parse_bound_spec(ctx.schema_version, node)
//!      - "depleted_pilot_counter_amount" => super::w8_bulk_sing_06::parse_depleted_pilot_counter_amount_spec(ctx.schema_version, node)
//!      - "nonowned_spell_only" => super::w8_bulk_sing_06::parse_nonowned_spell_only_spec(ctx.schema_version, node)
//!      - "brynhildr_exile_top_for_lore_turn" => super::w8_bulk_sing_06::parse_brynhildr_exile_top_for_lore_turn_spec(ctx.schema_version, node)
//!      - "gem" => super::w8_bulk_sing_06::parse_gem_spec(ctx.schema_version, node)
//!      - "feeding" => super::w8_bulk_sing_06::parse_feeding_spec(ctx.schema_version, node)
//!      - "abzan_beastmaster_greatest_toughness_draw" => super::w8_bulk_sing_06::parse_abzan_beastmaster_greatest_toughness_draw_spec(ctx.schema_version, node)
//!      - "life_gained_pay_token" => super::w8_bulk_sing_06::parse_life_gained_pay_token_spec(ctx.schema_version, node)
//!      - "etb_mana_spent_graveyard_return" => super::w8_bulk_sing_06::parse_etb_mana_spent_graveyard_return_spec(ctx.schema_version, node)
//!      - "ability.static.opponent-venture-limit.v1" => super::w8_bulk_sing_06::parse_ability_static_opponent_venture_limit_v1_spec(ctx.schema_version, node)
//!      - "permission.cast.command-graveyard-exile.v1" => super::w8_bulk_sing_06::parse_permission_cast_command_graveyard_exile_v1_spec(ctx.schema_version, node)
//!      - "replacement.damage.equipped_combat_double_dealt.v1" => super::w8_bulk_sing_06::parse_replacement_damage_equipped_combat_double_dealt_v1_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.commander-entry-counters.v1" => super::w8_bulk_sing_06::parse_ability_activated_mana_commander_entry_counters_v1_spec(ctx.schema_version, node)
//!      - "rule.spell.demonstrate.battlefield-grant.v1" => super::w8_bulk_sing_06::parse_rule_spell_demonstrate_battlefield_grant_v1_spec(ctx.schema_version, node)
//!      - "continuous.color.all-cards-spells-permanents-colorless.v1" => super::w8_bulk_sing_06::parse_continuous_color_all_cards_spells_permanents_colorless_v1_spec(ctx.schema_version, node)
//!      - "continuous.ability.combat-counterpart-lifelink.v1" => super::w8_bulk_sing_06::parse_continuous_ability_combat_counterpart_lifelink_v1_spec(ctx.schema_version, node)
//!      - "rule.spell.ripple.battlefield-grant.v1" => super::w8_bulk_sing_06::parse_rule_spell_ripple_battlefield_grant_v1_spec(ctx.schema_version, node)
//!      - "ability.static.crew-toughness-contribution.v1" => super::w8_bulk_sing_06::parse_ability_static_crew_toughness_contribution_v1_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.commander-type-scry.v1" => super::w8_bulk_sing_06::parse_ability_activated_mana_commander_type_scry_v1_spec(ctx.schema_version, node)
//!      - "continuous.ability.hand-warp-grant.v1" => super::w8_bulk_sing_06::parse_continuous_ability_hand_warp_grant_v1_spec(ctx.schema_version, node)
//!      - "ability.static.story-dwarf-trigger-multiplier.v1" => super::w8_bulk_sing_06::parse_ability_static_story_dwarf_trigger_multiplier_v1_spec(ctx.schema_version, node)
//!      - "life.total.prohibition.controller.v1" => super::w8_bulk_sing_06::parse_life_total_prohibition_controller_v1_spec(ctx.schema_version, node)
//!      - "ability.trigger.ward.fixed-waterbend.v1" => super::w8_bulk_sing_06::parse_ability_trigger_ward_fixed_waterbend_v1_spec(ctx.schema_version, node)
//!      - "active-player-creature-power-prevent-combat-v1" => super::w8_bulk_sing_06::parse_active_player_creature_power_prevent_combat_v1_spec(ctx.schema_version, node)
//!      - "draw-exile-top-turn-play-v1" => super::w8_bulk_sing_06::parse_draw_exile_top_turn_play_v1_spec(ctx.schema_version, node)
//!      - "off-turn-opponent-cast-elephant-v1" => super::w8_bulk_sing_06::parse_off_turn_opponent_cast_elephant_v1_spec(ctx.schema_version, node)
//!      - "destroy-target-permanent-v2-fixed-exactly-3-target-set-v1" => super::w8_bulk_sing_06::parse_destroy_target_permanent_v2_fixed_exactly_3_target_set_v1_spec(ctx.schema_version, node)
//!      - "reveal-top-split-hand-graveyard-v1" => super::w8_bulk_sing_06::parse_reveal_top_split_hand_graveyard_v1_spec(ctx.schema_version, node)
//!      - "announced-mana-value-target-v1+fixed-saga-finality-haste-reanimation-v1" => super::w8_bulk_sing_06::parse_announced_mana_value_target_v1_fixed_saga_finality_haste_reanimation_v1_spec(ctx.schema_version, node)

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_SING_06_SCHEMA_VERSION: u16 = 6;

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_SING_06_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_BULK_SING_06_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn expect_exact_object<'a>(
    value: &'a Value,
    expected: &[&str],
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))?;
    if !has_exact_keys(map, expected) {
        let mut got: Vec<&str> = map.keys().map(String::as_str).collect();
        got.sort_unstable();
        let mut exp: Vec<&str> = expected.to_vec();
        exp.sort_unstable();
        return Err(LoweringError::native(format!(
            "{label} keys mismatch: expected {exp:?}, got {got:?}"
        )));
    }
    Ok(map)
}

fn parse_strict_typed<T: for<'de> Deserialize<'de>>(
    schema_version: u16,
    value: &Value,
    expected_keys: &[&str],
    expected_tag: Option<(&str, &str)>,
    label: &str,
) -> LoweringResult<T> {
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, expected_keys, label)?;
    if let Some((tag_key, tag_expected)) = expected_tag {
        let tag_val = map
            .get(tag_key)
            .and_then(Value::as_str)
            .unwrap_or_default();
        if tag_val != tag_expected {
            return Err(LoweringError::native(format!(
                "{label} expected {tag_key}={tag_expected:?}, got {tag_val:?}"
            )));
        }
    }
    serde_json::from_value(value.clone())
        .map_err(|err| LoweringError::native(format!("{label} invalid payload: {err}")))
}

// Exact-key tables
const MANA_RESTRICTION_V1_ABILITY_SUBTYPES_ANY_DINOSAUR_SPELL_SUBTYPES_ANY_DINOSAUR_KEYS: &[&str] = &["ability_id", "cost_text", "effect_text", "life_payment", "line_index", "mana_cost", "modes", "oracle_line", "sacrifice_source", "spend_restriction", "tap_source"];
const MANA_RESTRICTION_V1_SPELL_SUBTYPES_ANY_EQUIPMENT_KNIGHT_KEYS: &[&str] = &["ability_id", "cost_text", "effect_text", "life_payment", "line_index", "mana_cost", "modes", "oracle_line", "sacrifice_source", "spend_restriction", "tap_source"];
const FOUL_TONGUE_SHRIEK_ATTACKING_DRAIN_KEYS: &[&str] = &["op", "player", "version"];
const LIFE_GAIN_EQUAL_LIFE_DRAW_KEYS: &[&str] = &["amount", "kind"];
const MANA_RESTRICTION_V1_SPELL_SUBTYPES_ANY_MOUNT_VEHICLE_KEYS: &[&str] = &["ability_id", "cost_text", "effect_text", "life_payment", "line_index", "mana_cost", "modes", "oracle_line", "sacrifice_source", "spend_restriction", "tap_source"];
const X_MANA_VALUE_MAX_KEYS: &[&str] = &["categories", "count", "types_any", "up_to", "x_mana_value_max", "zones"];
const MANA_RESTRICTION_V1_SPELL_SUBTYPES_ANY_PILOT_VEHICLE_KEYS: &[&str] = &["ability_id", "cost_text", "effect_text", "life_payment", "line_index", "mana_cost", "modes", "oracle_line", "sacrifice_source", "spend_restriction", "tap_source"];
const MANA_RESTRICTION_V1_SPELL_CREATURE_SUBTYPES_ANY_DRAGON_KEYS: &[&str] = &["ability_id", "cost_text", "effect_text", "life_payment", "line_index", "mana_cost", "modes", "oracle_line", "sacrifice_source", "spend_restriction", "tap_source"];
const CONTROLLER_LARGEST_CREATURE_TYPE_GROUP_KEYS: &[&str] = &["amount", "counter_name", "fact", "fact_parameter", "kind", "predicate", "quantity", "schema_version"];
const RALLY_KEYS: &[&str] = &["binding_id", "characteristic", "coefficient", "counter_name", "history_fact", "kind", "origin", "schema_version"];
const LIFE_GAIN_CAPPED_GENERIC_DRAW_KEYS: &[&str] = &["kind", "limit"];
const EXCLUDED_PLAYER_SEAT_KEYS: &[&str] = &["categories", "count", "excluded_player_seat", "zones"];
const ATTACK_SACRIFICE_POWER_DRAW_TOUGHNESS_LOSS_KEYS: &[&str] = &["actor", "attack_sacrifice_power_draw_toughness_loss", "count", "exclude_ref", "op", "players", "predicate", "prompt", "then", "zone"];
const PALLIATION_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const OPTIONAL_KEYS: &[&str] = &["count", "destination", "op", "optional", "reveal", "schema_version", "searching_player", "selector", "shuffle_after", "zone"];
const EQUIPPED_DEATH_LIFE_DRAW_KEYS: &[&str] = &["equipped_death_life_draw", "op", "player", "schema_version"];
const BOUND_KEYS: &[&str] = &["bound", "count", "destination", "op", "reveal", "schema_version", "selector", "shuffle_after", "shuffle_before_placement", "zone"];
const DEPLETED_PILOT_COUNTER_AMOUNT_KEYS: &[&str] = &["controller", "depleted_pilot_counter_amount", "op", "tokens"];
const NONOWNED_SPELL_ONLY_KEYS: &[&str] = &["ability_id", "cost_text", "effect_text", "life_payment", "line_index", "mana_cost", "modes", "oracle_line", "sacrifice_source", "spend_restriction", "tap_source"];
const BRYNHILDR_EXILE_TOP_FOR_LORE_TURN_KEYS: &[&str] = &["op", "player", "schema_version"];
const GEM_KEYS: &[&str] = &["amount_spec", "counter_name", "event", "handler_id", "rule_id", "schema_version"];
const FEEDING_KEYS: &[&str] = &["amount", "counter_name", "kind", "predicate", "requirements", "schema_version", "source_ref"];
const ABZAN_BEASTMASTER_GREATEST_TOUGHNESS_DRAW_KEYS: &[&str] = &["op", "player"];
const LIFE_GAINED_PAY_TOKEN_KEYS: &[&str] = &["life_gained_pay_token", "life_gained_pay_token_version", "op"];
const ETB_MANA_SPENT_GRAVEYARD_RETURN_KEYS: &[&str] = &["controller", "destination", "etb_mana_spent_return_version", "max_mana_value_source", "op", "permanent_only", "types_none"];
const ABILITY_STATIC_OPPONENT_VENTURE_LIMIT_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const PERMISSION_CAST_COMMAND_GRAVEYARD_EXILE_V1_KEYS: &[&str] = &["event", "grant", "handler_id", "requires_complete_card_program", "schema_version"];
const REPLACEMENT_DAMAGE_EQUIPPED_COMBAT_DOUBLE_DEALT_V1_KEYS: &[&str] = &["condition", "event", "handler_id", "modification", "schema_version"];
const ABILITY_ACTIVATED_MANA_COMMANDER_ENTRY_COUNTERS_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const RULE_SPELL_DEMONSTRATE_BATTLEFIELD_GRANT_V1_KEYS: &[&str] = &["event", "grant", "handler_id", "requires_complete_card_program", "schema_version"];
const CONTINUOUS_COLOR_ALL_CARDS_SPELLS_PERMANENTS_COLORLESS_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const CONTINUOUS_ABILITY_COMBAT_COUNTERPART_LIFELINK_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const RULE_SPELL_RIPPLE_BATTLEFIELD_GRANT_V1_KEYS: &[&str] = &["event", "grant", "handler_id", "requires_complete_card_program", "schema_version"];
const ABILITY_STATIC_CREW_TOUGHNESS_CONTRIBUTION_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const ABILITY_ACTIVATED_MANA_COMMANDER_TYPE_SCRY_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const CONTINUOUS_ABILITY_HAND_WARP_GRANT_V1_KEYS: &[&str] = &["cost_text", "event", "handler_id", "predicates_any", "schema_version"];
const ABILITY_STATIC_STORY_DWARF_TRIGGER_MULTIPLIER_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const LIFE_TOTAL_PROHIBITION_CONTROLLER_V1_KEYS: &[&str] = &["affected_player_relation", "event", "handler_id", "schema_version"];
const ABILITY_TRIGGER_WARD_FIXED_WATERBEND_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const ACTIVE_PLAYER_CREATURE_POWER_PREVENT_COMBAT_V1_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const DRAW_EXILE_TOP_TURN_PLAY_V1_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const OFF_TURN_OPPONENT_CAST_ELEPHANT_V1_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const DESTROY_TARGET_PERMANENT_V2_FIXED_EXACTLY_3_TARGET_SET_V1_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const REVEAL_TOP_SPLIT_HAND_GRAVEYARD_V1_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const ANNOUNCED_MANA_VALUE_TARGET_V1_FIXED_SAGA_FINALITY_HASTE_REANIMATION_V1_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "card_program_admission", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];

// ---------------------------------------------------------------------------
// Nested Strict Payloads
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaRestrictionV1AbilitySubtypesAnyDinosaurSpellSubtypesAnyDinosaurSpecManaCost {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "GENERIC")]
    pub generic: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaRestrictionV1AbilitySubtypesAnyDinosaurSpellSubtypesAnyDinosaurSpecModesItemBundle {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaRestrictionV1AbilitySubtypesAnyDinosaurSpellSubtypesAnyDinosaurSpecModesItem {
    pub bundle: ManaRestrictionV1AbilitySubtypesAnyDinosaurSpellSubtypesAnyDinosaurSpecModesItemBundle,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaRestrictionV1SpellSubtypesAnyEquipmentKnightSpecManaCost {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "GENERIC")]
    pub generic: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaRestrictionV1SpellSubtypesAnyEquipmentKnightSpecModesItemBundle {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaRestrictionV1SpellSubtypesAnyEquipmentKnightSpecModesItem {
    pub bundle: ManaRestrictionV1SpellSubtypesAnyEquipmentKnightSpecModesItemBundle,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaRestrictionV1SpellSubtypesAnyMountVehicleSpecManaCost {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "GENERIC")]
    pub generic: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaRestrictionV1SpellSubtypesAnyMountVehicleSpecModesItemBundle {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaRestrictionV1SpellSubtypesAnyMountVehicleSpecModesItem {
    pub bundle: ManaRestrictionV1SpellSubtypesAnyMountVehicleSpecModesItemBundle,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaRestrictionV1SpellSubtypesAnyPilotVehicleSpecManaCost {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "GENERIC")]
    pub generic: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaRestrictionV1SpellSubtypesAnyPilotVehicleSpecModesItemBundle {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaRestrictionV1SpellSubtypesAnyPilotVehicleSpecModesItem {
    pub bundle: ManaRestrictionV1SpellSubtypesAnyPilotVehicleSpecModesItemBundle,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaRestrictionV1SpellCreatureSubtypesAnyDragonSpecManaCost {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "GENERIC")]
    pub generic: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaRestrictionV1SpellCreatureSubtypesAnyDragonSpecModesItemBundle {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaRestrictionV1SpellCreatureSubtypesAnyDragonSpecModesItem {
    pub bundle: ManaRestrictionV1SpellCreatureSubtypesAnyDragonSpecModesItemBundle,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttackSacrificePowerDrawToughnessLossSpecAttackSacrificePowerDrawToughnessLoss {
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttackSacrificePowerDrawToughnessLossSpecPredicate {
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
pub struct OptionalSpecCount {
    pub maximum: i64,
    pub minimum: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalSpecSelector {
    pub subtypes_any: Vec<String>,
    pub types_any: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BoundSpecBound {
    pub binding_id: Option<Value>,
    pub characteristic: String,
    pub coefficient: i64,
    pub history_fact: Option<Value>,
    pub kind: String,
    pub origin: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BoundSpecCount {
    pub maximum: Option<Value>,
    pub minimum: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BoundSpecSelector {
    pub supertypes: Vec<String>,
    pub types: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DepletedPilotCounterAmountSpecDepletedPilotCounterAmount {
    pub binding_id: Option<Value>,
    pub characteristic: Option<Value>,
    pub coefficient: i64,
    pub counter_name: String,
    pub history_fact: Option<Value>,
    pub kind: String,
    pub origin: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DepletedPilotCounterAmountSpecAbilityFragmentValue {
    pub amount: i64,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DepletedPilotCounterAmountSpecAbilityFragment {
    pub kind: String,
    pub value: DepletedPilotCounterAmountSpecAbilityFragmentValue,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DepletedPilotCounterAmountSpecTokensItemCharacteristics {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub ability_fragments: Option<Vec<DepletedPilotCounterAmountSpecAbilityFragment>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub activated_ability_profile: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub colors: Option<Vec<String>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub display_text: Option<String>,
    pub literal_token_name_version: i64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub power: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub toughness: Option<String>,
    pub type_line: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DepletedPilotCounterAmountSpecTokensItem {
    pub characteristics: DepletedPilotCounterAmountSpecTokensItemCharacteristics,
    pub name: String,
    pub quantity: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NonownedSpellOnlySpecManaCost {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "GENERIC")]
    pub generic: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NonownedSpellOnlySpecModesItemBundle {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NonownedSpellOnlySpecModesItem {
    pub bundle: NonownedSpellOnlySpecModesItemBundle,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GemSpecAmountSpec {
    pub calculation: String,
    pub coefficient: i64,
    pub minimum: Option<Value>,
    pub offset: i64,
    pub quantity: Option<Value>,
    pub value_source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeGainedPayTokenSpecLifeGainedPayToken {
    pub colors: Vec<String>,
    pub controller: String,
    pub keywords: Vec<String>,
    pub subtypes: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionCastCommandGraveyardExileV1SpecGrantPredicatesAnyItem {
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
    pub types_any: Vec<String>,
    pub zones: Vec<Value>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionCastCommandGraveyardExileV1SpecGrant {
    pub cast_rider: String,
    pub origins: Vec<String>,
    pub predicates_any: Vec<PermissionCastCommandGraveyardExileV1SpecGrantPredicatesAnyItem>,
    pub schema_version: i64,
    pub source_scope: String,
    pub without_mana_cost: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementDamageEquippedCombatDoubleDealtV1SpecCondition {
    pub combat: bool,
    pub source_controller_relation: String,
    pub source_types_all: Vec<Value>,
    pub target_controller_relation: String,
    pub target_kinds: Vec<String>,
    pub target_types_all: Vec<Value>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementDamageEquippedCombatDoubleDealtV1SpecModification {
    pub additional: i64,
    pub multiplier: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaCommanderEntryCountersV1SpecAbilityManaCost {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "GENERIC")]
    pub generic: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaCommanderEntryCountersV1SpecAbility {
    pub ability_id: String,
    pub commander_entry_counters: bool,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaCommanderEntryCountersV1SpecAbilityManaCost,
    pub oracle_line: String,
    pub query: Option<Value>,
    pub relation: String,
    pub sacrifice_source: bool,
    pub selection: String,
    pub tap_source: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RuleSpellDemonstrateBattlefieldGrantV1SpecGrantFragment {
    pub ability_id: String,
    pub event: String,
    pub label: String,
    pub schema_version: i64,
    pub semantic_key: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RuleSpellDemonstrateBattlefieldGrantV1SpecGrant {
    pub fragment: RuleSpellDemonstrateBattlefieldGrantV1SpecGrantFragment,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RuleSpellRippleBattlefieldGrantV1SpecGrantFragment {
    pub ability_id: String,
    pub event: String,
    pub label: String,
    pub schema_version: i64,
    pub semantic_key: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RuleSpellRippleBattlefieldGrantV1SpecGrant {
    pub fragment: RuleSpellRippleBattlefieldGrantV1SpecGrantFragment,
    pub keyword_count: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticCrewToughnessContributionV1SpecFragmentValue {
    pub saddle_mounts: bool,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticCrewToughnessContributionV1SpecFragment {
    pub kind: String,
    pub value: AbilityStaticCrewToughnessContributionV1SpecFragmentValue,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaCommanderTypeScryV1SpecAbilityManaCost {
    #[serde(rename = "B")]
    pub b: i64,
    #[serde(rename = "C")]
    pub c: i64,
    #[serde(rename = "G")]
    pub g: i64,
    #[serde(rename = "GENERIC")]
    pub generic: i64,
    #[serde(rename = "R")]
    pub r: i64,
    #[serde(rename = "U")]
    pub u: i64,
    #[serde(rename = "W")]
    pub w: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaCommanderTypeScryV1SpecAbility {
    pub ability_id: String,
    pub commander_type_scry: bool,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: AbilityActivatedManaCommanderTypeScryV1SpecAbilityManaCost,
    pub oracle_line: String,
    pub query: Option<Value>,
    pub relation: String,
    pub sacrifice_source: bool,
    pub selection: String,
    pub tap_source: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityHandWarpGrantV1SpecPredicatesAnyItem {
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
pub struct AbilityTriggerWardFixedWaterbendV1SpecFragmentValue {
    pub schema_version: i64,
    pub waterbend_cost: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityTriggerWardFixedWaterbendV1SpecFragment {
    pub kind: String,
    pub value: AbilityTriggerWardFixedWaterbendV1SpecFragmentValue,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivePlayerCreaturePowerPreventCombatV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawExileTopTurnPlayV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OffTurnOpponentCastElephantV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyTargetPermanentV2FixedExactly3TargetSetV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealTopSplitHandGraveyardV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AnnouncedManaValueTargetV1FixedSagaFinalityHasteReanimationV1SpecCardProgramAdmission {
    pub material_residual_count: i64,
    pub oracle_ir_status: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AnnouncedManaValueTargetV1FixedSagaFinalityHasteReanimationV1SpecSourceSpan {
    pub end: i64,
    pub line: i64,
    pub start: i64,
}

// ---------------------------------------------------------------------------
// Top-Level Singleton Specs & Public Parsers (45 total)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaRestrictionV1AbilitySubtypesAnyDinosaurSpellSubtypesAnyDinosaurSpec {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: ManaRestrictionV1AbilitySubtypesAnyDinosaurSpellSubtypesAnyDinosaurSpecManaCost,
    pub modes: Vec<ManaRestrictionV1AbilitySubtypesAnyDinosaurSpellSubtypesAnyDinosaurSpecModesItem>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub spend_restriction: String,
    pub tap_source: bool,
}

pub fn parse_mana_restriction_v1_ability_subtypes_any_dinosaur_spell_subtypes_any_dinosaur_spec(schema_version: u16, node: &Value) -> LoweringResult<ManaRestrictionV1AbilitySubtypesAnyDinosaurSpellSubtypesAnyDinosaurSpec> {
    parse_strict_typed(
        schema_version,
        node,
        MANA_RESTRICTION_V1_ABILITY_SUBTYPES_ANY_DINOSAUR_SPELL_SUBTYPES_ANY_DINOSAUR_KEYS,
        Some(("spend_restriction", "mana-restriction-v1|ability.subtypes_any=dinosaur|spell.subtypes_any=dinosaur")),
        "mana-restriction-v1|ability.subtypes_any=dinosaur|spell.subtypes_any=dinosaur",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaRestrictionV1SpellSubtypesAnyEquipmentKnightSpec {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: ManaRestrictionV1SpellSubtypesAnyEquipmentKnightSpecManaCost,
    pub modes: Vec<ManaRestrictionV1SpellSubtypesAnyEquipmentKnightSpecModesItem>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub spend_restriction: String,
    pub tap_source: bool,
}

pub fn parse_mana_restriction_v1_spell_subtypes_any_equipment_knight_spec(schema_version: u16, node: &Value) -> LoweringResult<ManaRestrictionV1SpellSubtypesAnyEquipmentKnightSpec> {
    parse_strict_typed(
        schema_version,
        node,
        MANA_RESTRICTION_V1_SPELL_SUBTYPES_ANY_EQUIPMENT_KNIGHT_KEYS,
        Some(("spend_restriction", "mana-restriction-v1|spell.subtypes_any=equipment,knight")),
        "mana-restriction-v1|spell.subtypes_any=equipment,knight",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FoulTongueShriekAttackingDrainSpec {
    pub op: String,
    pub player: String,
    pub version: i64,
}

pub fn parse_foul_tongue_shriek_attacking_drain_spec(schema_version: u16, node: &Value) -> LoweringResult<FoulTongueShriekAttackingDrainSpec> {
    parse_strict_typed(
        schema_version,
        node,
        FOUL_TONGUE_SHRIEK_ATTACKING_DRAIN_KEYS,
        Some(("op", "foul_tongue_shriek_attacking_drain")),
        "foul_tongue_shriek_attacking_drain",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeGainEqualLifeDrawSpec {
    pub amount: String,
    pub kind: String,
}

pub fn parse_life_gain_equal_life_draw_spec(schema_version: u16, node: &Value) -> LoweringResult<LifeGainEqualLifeDrawSpec> {
    parse_strict_typed(
        schema_version,
        node,
        LIFE_GAIN_EQUAL_LIFE_DRAW_KEYS,
        Some(("kind", "life_gain_equal_life_draw")),
        "life_gain_equal_life_draw",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaRestrictionV1SpellSubtypesAnyMountVehicleSpec {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: ManaRestrictionV1SpellSubtypesAnyMountVehicleSpecManaCost,
    pub modes: Vec<ManaRestrictionV1SpellSubtypesAnyMountVehicleSpecModesItem>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub spend_restriction: String,
    pub tap_source: bool,
}

pub fn parse_mana_restriction_v1_spell_subtypes_any_mount_vehicle_spec(schema_version: u16, node: &Value) -> LoweringResult<ManaRestrictionV1SpellSubtypesAnyMountVehicleSpec> {
    parse_strict_typed(
        schema_version,
        node,
        MANA_RESTRICTION_V1_SPELL_SUBTYPES_ANY_MOUNT_VEHICLE_KEYS,
        Some(("spend_restriction", "mana-restriction-v1|spell.subtypes_any=mount,vehicle")),
        "mana-restriction-v1|spell.subtypes_any=mount,vehicle",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct XManaValueMaxSpec {
    pub categories: Vec<String>,
    pub count: i64,
    pub types_any: Vec<String>,
    pub up_to: i64,
    pub x_mana_value_max: bool,
    pub zones: Vec<String>,
}

pub fn parse_x_mana_value_max_spec(schema_version: u16, node: &Value) -> LoweringResult<XManaValueMaxSpec> {
    parse_strict_typed(
        schema_version,
        node,
        X_MANA_VALUE_MAX_KEYS,
        None,
        "x_mana_value_max",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaRestrictionV1SpellSubtypesAnyPilotVehicleSpec {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: ManaRestrictionV1SpellSubtypesAnyPilotVehicleSpecManaCost,
    pub modes: Vec<ManaRestrictionV1SpellSubtypesAnyPilotVehicleSpecModesItem>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub spend_restriction: String,
    pub tap_source: bool,
}

pub fn parse_mana_restriction_v1_spell_subtypes_any_pilot_vehicle_spec(schema_version: u16, node: &Value) -> LoweringResult<ManaRestrictionV1SpellSubtypesAnyPilotVehicleSpec> {
    parse_strict_typed(
        schema_version,
        node,
        MANA_RESTRICTION_V1_SPELL_SUBTYPES_ANY_PILOT_VEHICLE_KEYS,
        Some(("spend_restriction", "mana-restriction-v1|spell.subtypes_any=pilot,vehicle")),
        "mana-restriction-v1|spell.subtypes_any=pilot,vehicle",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaRestrictionV1SpellCreatureSubtypesAnyDragonSpec {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: ManaRestrictionV1SpellCreatureSubtypesAnyDragonSpecManaCost,
    pub modes: Vec<ManaRestrictionV1SpellCreatureSubtypesAnyDragonSpecModesItem>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub spend_restriction: String,
    pub tap_source: bool,
}

pub fn parse_mana_restriction_v1_spell_creature_subtypes_any_dragon_spec(schema_version: u16, node: &Value) -> LoweringResult<ManaRestrictionV1SpellCreatureSubtypesAnyDragonSpec> {
    parse_strict_typed(
        schema_version,
        node,
        MANA_RESTRICTION_V1_SPELL_CREATURE_SUBTYPES_ANY_DRAGON_KEYS,
        Some(("spend_restriction", "mana-restriction-v1|spell.creature_subtypes_any=dragon")),
        "mana-restriction-v1|spell.creature_subtypes_any=dragon",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ControllerLargestCreatureTypeGroupSpec {
    pub amount: i64,
    pub counter_name: Option<Value>,
    pub fact: String,
    pub fact_parameter: Option<Value>,
    pub kind: String,
    pub predicate: Option<Value>,
    pub quantity: Option<Value>,
    pub schema_version: i64,
}

pub fn parse_controller_largest_creature_type_group_spec(schema_version: u16, node: &Value) -> LoweringResult<ControllerLargestCreatureTypeGroupSpec> {
    parse_strict_typed(
        schema_version,
        node,
        CONTROLLER_LARGEST_CREATURE_TYPE_GROUP_KEYS,
        Some(("fact", "controller_largest_creature_type_group")),
        "controller_largest_creature_type_group",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RallySpec {
    pub binding_id: String,
    pub characteristic: Option<Value>,
    pub coefficient: i64,
    pub counter_name: String,
    pub history_fact: Option<Value>,
    pub kind: String,
    pub origin: String,
    pub schema_version: i64,
}

pub fn parse_rally_spec(schema_version: u16, node: &Value) -> LoweringResult<RallySpec> {
    parse_strict_typed(
        schema_version,
        node,
        RALLY_KEYS,
        Some(("counter_name", "rally")),
        "rally",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeGainCappedGenericDrawSpec {
    pub kind: String,
    pub limit: String,
}

pub fn parse_life_gain_capped_generic_draw_spec(schema_version: u16, node: &Value) -> LoweringResult<LifeGainCappedGenericDrawSpec> {
    parse_strict_typed(
        schema_version,
        node,
        LIFE_GAIN_CAPPED_GENERIC_DRAW_KEYS,
        Some(("kind", "life_gain_capped_generic_draw")),
        "life_gain_capped_generic_draw",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExcludedPlayerSeatSpec {
    pub categories: Vec<String>,
    pub count: i64,
    pub excluded_player_seat: String,
    pub zones: Vec<String>,
}

pub fn parse_excluded_player_seat_spec(schema_version: u16, node: &Value) -> LoweringResult<ExcludedPlayerSeatSpec> {
    parse_strict_typed(
        schema_version,
        node,
        EXCLUDED_PLAYER_SEAT_KEYS,
        None,
        "excluded_player_seat",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttackSacrificePowerDrawToughnessLossSpec {
    pub actor: String,
    pub attack_sacrifice_power_draw_toughness_loss: AttackSacrificePowerDrawToughnessLossSpecAttackSacrificePowerDrawToughnessLoss,
    pub count: i64,
    pub exclude_ref: String,
    pub op: String,
    pub players: Vec<String>,
    pub predicate: AttackSacrificePowerDrawToughnessLossSpecPredicate,
    pub prompt: String,
    pub then: String,
    pub zone: String,
}

pub fn parse_attack_sacrifice_power_draw_toughness_loss_spec(schema_version: u16, node: &Value) -> LoweringResult<AttackSacrificePowerDrawToughnessLossSpec> {
    parse_strict_typed(
        schema_version,
        node,
        ATTACK_SACRIFICE_POWER_DRAW_TOUGHNESS_LOSS_KEYS,
        None,
        "attack_sacrifice_power_draw_toughness_loss",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PalliationSpec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

pub fn parse_palliation_spec(schema_version: u16, node: &Value) -> LoweringResult<PalliationSpec> {
    parse_strict_typed(
        schema_version,
        node,
        PALLIATION_KEYS,
        Some(("counter", "palliation")),
        "palliation",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalSpec {
    pub count: OptionalSpecCount,
    pub destination: String,
    pub op: String,
    pub optional: bool,
    pub reveal: bool,
    pub schema_version: i64,
    pub searching_player: String,
    pub selector: OptionalSpecSelector,
    pub shuffle_after: bool,
    pub zone: String,
}

pub fn parse_optional_spec(schema_version: u16, node: &Value) -> LoweringResult<OptionalSpec> {
    parse_strict_typed(
        schema_version,
        node,
        OPTIONAL_KEYS,
        None,
        "optional",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EquippedDeathLifeDrawSpec {
    pub equipped_death_life_draw: i64,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

pub fn parse_equipped_death_life_draw_spec(schema_version: u16, node: &Value) -> LoweringResult<EquippedDeathLifeDrawSpec> {
    parse_strict_typed(
        schema_version,
        node,
        EQUIPPED_DEATH_LIFE_DRAW_KEYS,
        None,
        "equipped_death_life_draw",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BoundSpec {
    pub bound: BoundSpecBound,
    pub count: BoundSpecCount,
    pub destination: String,
    pub op: String,
    pub reveal: bool,
    pub schema_version: i64,
    pub selector: BoundSpecSelector,
    pub shuffle_after: bool,
    pub shuffle_before_placement: bool,
    pub zone: String,
}

pub fn parse_bound_spec(schema_version: u16, node: &Value) -> LoweringResult<BoundSpec> {
    parse_strict_typed(
        schema_version,
        node,
        BOUND_KEYS,
        None,
        "bound",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DepletedPilotCounterAmountSpec {
    pub controller: String,
    pub depleted_pilot_counter_amount: DepletedPilotCounterAmountSpecDepletedPilotCounterAmount,
    pub op: String,
    pub tokens: Vec<DepletedPilotCounterAmountSpecTokensItem>,
}

pub fn parse_depleted_pilot_counter_amount_spec(schema_version: u16, node: &Value) -> LoweringResult<DepletedPilotCounterAmountSpec> {
    parse_strict_typed(
        schema_version,
        node,
        DEPLETED_PILOT_COUNTER_AMOUNT_KEYS,
        None,
        "depleted_pilot_counter_amount",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NonownedSpellOnlySpec {
    pub ability_id: String,
    pub cost_text: String,
    pub effect_text: String,
    pub life_payment: i64,
    pub line_index: i64,
    pub mana_cost: NonownedSpellOnlySpecManaCost,
    pub modes: Vec<NonownedSpellOnlySpecModesItem>,
    pub oracle_line: String,
    pub sacrifice_source: bool,
    pub spend_restriction: String,
    pub tap_source: bool,
}

pub fn parse_nonowned_spell_only_spec(schema_version: u16, node: &Value) -> LoweringResult<NonownedSpellOnlySpec> {
    parse_strict_typed(
        schema_version,
        node,
        NONOWNED_SPELL_ONLY_KEYS,
        Some(("spend_restriction", "nonowned_spell_only")),
        "nonowned_spell_only",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BrynhildrExileTopForLoreTurnSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

pub fn parse_brynhildr_exile_top_for_lore_turn_spec(schema_version: u16, node: &Value) -> LoweringResult<BrynhildrExileTopForLoreTurnSpec> {
    parse_strict_typed(
        schema_version,
        node,
        BRYNHILDR_EXILE_TOP_FOR_LORE_TURN_KEYS,
        Some(("op", "brynhildr_exile_top_for_lore_turn")),
        "brynhildr_exile_top_for_lore_turn",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GemSpec {
    pub amount_spec: GemSpecAmountSpec,
    pub counter_name: String,
    pub event: String,
    pub handler_id: String,
    pub rule_id: String,
    pub schema_version: i64,
}

pub fn parse_gem_spec(schema_version: u16, node: &Value) -> LoweringResult<GemSpec> {
    parse_strict_typed(
        schema_version,
        node,
        GEM_KEYS,
        Some(("counter_name", "gem")),
        "gem",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FeedingSpec {
    pub amount: i64,
    pub counter_name: String,
    pub kind: String,
    pub predicate: Option<Value>,
    pub requirements: Option<Value>,
    pub schema_version: i64,
    pub source_ref: String,
}

pub fn parse_feeding_spec(schema_version: u16, node: &Value) -> LoweringResult<FeedingSpec> {
    parse_strict_typed(
        schema_version,
        node,
        FEEDING_KEYS,
        Some(("counter_name", "feeding")),
        "feeding",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbzanBeastmasterGreatestToughnessDrawSpec {
    pub op: String,
    pub player: String,
}

pub fn parse_abzan_beastmaster_greatest_toughness_draw_spec(schema_version: u16, node: &Value) -> LoweringResult<AbzanBeastmasterGreatestToughnessDrawSpec> {
    parse_strict_typed(
        schema_version,
        node,
        ABZAN_BEASTMASTER_GREATEST_TOUGHNESS_DRAW_KEYS,
        Some(("op", "abzan_beastmaster_greatest_toughness_draw")),
        "abzan_beastmaster_greatest_toughness_draw",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeGainedPayTokenSpec {
    pub life_gained_pay_token: LifeGainedPayTokenSpecLifeGainedPayToken,
    pub life_gained_pay_token_version: i64,
    pub op: String,
}

pub fn parse_life_gained_pay_token_spec(schema_version: u16, node: &Value) -> LoweringResult<LifeGainedPayTokenSpec> {
    parse_strict_typed(
        schema_version,
        node,
        LIFE_GAINED_PAY_TOKEN_KEYS,
        Some(("op", "life_gained_pay_token")),
        "life_gained_pay_token",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbManaSpentGraveyardReturnSpec {
    pub controller: String,
    pub destination: String,
    pub etb_mana_spent_return_version: i64,
    pub max_mana_value_source: String,
    pub op: String,
    pub permanent_only: bool,
    pub types_none: Vec<String>,
}

pub fn parse_etb_mana_spent_graveyard_return_spec(schema_version: u16, node: &Value) -> LoweringResult<EtbManaSpentGraveyardReturnSpec> {
    parse_strict_typed(
        schema_version,
        node,
        ETB_MANA_SPENT_GRAVEYARD_RETURN_KEYS,
        Some(("op", "etb_mana_spent_graveyard_return")),
        "etb_mana_spent_graveyard_return",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticOpponentVentureLimitV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_opponent_venture_limit_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityStaticOpponentVentureLimitV1Spec> {
    parse_strict_typed(
        schema_version,
        node,
        ABILITY_STATIC_OPPONENT_VENTURE_LIMIT_V1_KEYS,
        Some(("handler_id", "ability.static.opponent-venture-limit.v1")),
        "ability.static.opponent-venture-limit.v1",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionCastCommandGraveyardExileV1Spec {
    pub event: String,
    pub grant: PermissionCastCommandGraveyardExileV1SpecGrant,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_permission_cast_command_graveyard_exile_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<PermissionCastCommandGraveyardExileV1Spec> {
    parse_strict_typed(
        schema_version,
        node,
        PERMISSION_CAST_COMMAND_GRAVEYARD_EXILE_V1_KEYS,
        Some(("handler_id", "permission.cast.command-graveyard-exile.v1")),
        "permission.cast.command-graveyard-exile.v1",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementDamageEquippedCombatDoubleDealtV1Spec {
    pub condition: ReplacementDamageEquippedCombatDoubleDealtV1SpecCondition,
    pub event: String,
    pub handler_id: String,
    pub modification: ReplacementDamageEquippedCombatDoubleDealtV1SpecModification,
    pub schema_version: i64,
}

pub fn parse_replacement_damage_equipped_combat_double_dealt_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementDamageEquippedCombatDoubleDealtV1Spec> {
    parse_strict_typed(
        schema_version,
        node,
        REPLACEMENT_DAMAGE_EQUIPPED_COMBAT_DOUBLE_DEALT_V1_KEYS,
        Some(("handler_id", "replacement.damage.equipped_combat_double_dealt.v1")),
        "replacement.damage.equipped_combat_double_dealt.v1",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaCommanderEntryCountersV1Spec {
    pub ability: AbilityActivatedManaCommanderEntryCountersV1SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_activated_mana_commander_entry_counters_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityActivatedManaCommanderEntryCountersV1Spec> {
    parse_strict_typed(
        schema_version,
        node,
        ABILITY_ACTIVATED_MANA_COMMANDER_ENTRY_COUNTERS_V1_KEYS,
        Some(("handler_id", "ability.activated.mana.commander-entry-counters.v1")),
        "ability.activated.mana.commander-entry-counters.v1",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RuleSpellDemonstrateBattlefieldGrantV1Spec {
    pub event: String,
    pub grant: RuleSpellDemonstrateBattlefieldGrantV1SpecGrant,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_rule_spell_demonstrate_battlefield_grant_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<RuleSpellDemonstrateBattlefieldGrantV1Spec> {
    parse_strict_typed(
        schema_version,
        node,
        RULE_SPELL_DEMONSTRATE_BATTLEFIELD_GRANT_V1_KEYS,
        Some(("handler_id", "rule.spell.demonstrate.battlefield-grant.v1")),
        "rule.spell.demonstrate.battlefield-grant.v1",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousColorAllCardsSpellsPermanentsColorlessV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_continuous_color_all_cards_spells_permanents_colorless_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousColorAllCardsSpellsPermanentsColorlessV1Spec> {
    parse_strict_typed(
        schema_version,
        node,
        CONTINUOUS_COLOR_ALL_CARDS_SPELLS_PERMANENTS_COLORLESS_V1_KEYS,
        Some(("handler_id", "continuous.color.all-cards-spells-permanents-colorless.v1")),
        "continuous.color.all-cards-spells-permanents-colorless.v1",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityCombatCounterpartLifelinkV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_continuous_ability_combat_counterpart_lifelink_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousAbilityCombatCounterpartLifelinkV1Spec> {
    parse_strict_typed(
        schema_version,
        node,
        CONTINUOUS_ABILITY_COMBAT_COUNTERPART_LIFELINK_V1_KEYS,
        Some(("handler_id", "continuous.ability.combat-counterpart-lifelink.v1")),
        "continuous.ability.combat-counterpart-lifelink.v1",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RuleSpellRippleBattlefieldGrantV1Spec {
    pub event: String,
    pub grant: RuleSpellRippleBattlefieldGrantV1SpecGrant,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_rule_spell_ripple_battlefield_grant_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<RuleSpellRippleBattlefieldGrantV1Spec> {
    parse_strict_typed(
        schema_version,
        node,
        RULE_SPELL_RIPPLE_BATTLEFIELD_GRANT_V1_KEYS,
        Some(("handler_id", "rule.spell.ripple.battlefield-grant.v1")),
        "rule.spell.ripple.battlefield-grant.v1",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticCrewToughnessContributionV1Spec {
    pub event: String,
    pub fragment: AbilityStaticCrewToughnessContributionV1SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_crew_toughness_contribution_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityStaticCrewToughnessContributionV1Spec> {
    parse_strict_typed(
        schema_version,
        node,
        ABILITY_STATIC_CREW_TOUGHNESS_CONTRIBUTION_V1_KEYS,
        Some(("handler_id", "ability.static.crew-toughness-contribution.v1")),
        "ability.static.crew-toughness-contribution.v1",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaCommanderTypeScryV1Spec {
    pub ability: AbilityActivatedManaCommanderTypeScryV1SpecAbility,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_activated_mana_commander_type_scry_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityActivatedManaCommanderTypeScryV1Spec> {
    parse_strict_typed(
        schema_version,
        node,
        ABILITY_ACTIVATED_MANA_COMMANDER_TYPE_SCRY_V1_KEYS,
        Some(("handler_id", "ability.activated.mana.commander-type-scry.v1")),
        "ability.activated.mana.commander-type-scry.v1",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityHandWarpGrantV1Spec {
    pub cost_text: String,
    pub event: String,
    pub handler_id: String,
    pub predicates_any: Vec<ContinuousAbilityHandWarpGrantV1SpecPredicatesAnyItem>,
    pub schema_version: i64,
}

pub fn parse_continuous_ability_hand_warp_grant_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousAbilityHandWarpGrantV1Spec> {
    parse_strict_typed(
        schema_version,
        node,
        CONTINUOUS_ABILITY_HAND_WARP_GRANT_V1_KEYS,
        Some(("handler_id", "continuous.ability.hand-warp-grant.v1")),
        "continuous.ability.hand-warp-grant.v1",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticStoryDwarfTriggerMultiplierV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_story_dwarf_trigger_multiplier_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityStaticStoryDwarfTriggerMultiplierV1Spec> {
    parse_strict_typed(
        schema_version,
        node,
        ABILITY_STATIC_STORY_DWARF_TRIGGER_MULTIPLIER_V1_KEYS,
        Some(("handler_id", "ability.static.story-dwarf-trigger-multiplier.v1")),
        "ability.static.story-dwarf-trigger-multiplier.v1",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeTotalProhibitionControllerV1Spec {
    pub affected_player_relation: String,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_life_total_prohibition_controller_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<LifeTotalProhibitionControllerV1Spec> {
    parse_strict_typed(
        schema_version,
        node,
        LIFE_TOTAL_PROHIBITION_CONTROLLER_V1_KEYS,
        Some(("handler_id", "life.total.prohibition.controller.v1")),
        "life.total.prohibition.controller.v1",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityTriggerWardFixedWaterbendV1Spec {
    pub event: String,
    pub fragment: AbilityTriggerWardFixedWaterbendV1SpecFragment,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_trigger_ward_fixed_waterbend_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityTriggerWardFixedWaterbendV1Spec> {
    parse_strict_typed(
        schema_version,
        node,
        ABILITY_TRIGGER_WARD_FIXED_WATERBEND_V1_KEYS,
        Some(("handler_id", "ability.trigger.ward.fixed-waterbend.v1")),
        "ability.trigger.ward.fixed-waterbend.v1",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivePlayerCreaturePowerPreventCombatV1Spec {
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
    pub source_span: ActivePlayerCreaturePowerPreventCombatV1SpecSourceSpan,
    pub template_id: String,
}

pub fn parse_active_player_creature_power_prevent_combat_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivePlayerCreaturePowerPreventCombatV1Spec> {
    parse_strict_typed(
        schema_version,
        node,
        ACTIVE_PLAYER_CREATURE_POWER_PREVENT_COMBAT_V1_KEYS,
        Some(("template_id", "active-player-creature-power-prevent-combat-v1")),
        "active-player-creature-power-prevent-combat-v1",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawExileTopTurnPlayV1Spec {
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
    pub source_span: DrawExileTopTurnPlayV1SpecSourceSpan,
    pub template_id: String,
}

pub fn parse_draw_exile_top_turn_play_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<DrawExileTopTurnPlayV1Spec> {
    parse_strict_typed(
        schema_version,
        node,
        DRAW_EXILE_TOP_TURN_PLAY_V1_KEYS,
        Some(("template_id", "draw-exile-top-turn-play-v1")),
        "draw-exile-top-turn-play-v1",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OffTurnOpponentCastElephantV1Spec {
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
    pub source_span: OffTurnOpponentCastElephantV1SpecSourceSpan,
    pub template_id: String,
}

pub fn parse_off_turn_opponent_cast_elephant_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<OffTurnOpponentCastElephantV1Spec> {
    parse_strict_typed(
        schema_version,
        node,
        OFF_TURN_OPPONENT_CAST_ELEPHANT_V1_KEYS,
        Some(("template_id", "off-turn-opponent-cast-elephant-v1")),
        "off-turn-opponent-cast-elephant-v1",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroyTargetPermanentV2FixedExactly3TargetSetV1Spec {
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
    pub source_span: DestroyTargetPermanentV2FixedExactly3TargetSetV1SpecSourceSpan,
    pub template_id: String,
}

pub fn parse_destroy_target_permanent_v2_fixed_exactly_3_target_set_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<DestroyTargetPermanentV2FixedExactly3TargetSetV1Spec> {
    parse_strict_typed(
        schema_version,
        node,
        DESTROY_TARGET_PERMANENT_V2_FIXED_EXACTLY_3_TARGET_SET_V1_KEYS,
        Some(("template_id", "destroy-target-permanent-v2-fixed-exactly-3-target-set-v1")),
        "destroy-target-permanent-v2-fixed-exactly-3-target-set-v1",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealTopSplitHandGraveyardV1Spec {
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
    pub source_span: RevealTopSplitHandGraveyardV1SpecSourceSpan,
    pub template_id: String,
}

pub fn parse_reveal_top_split_hand_graveyard_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<RevealTopSplitHandGraveyardV1Spec> {
    parse_strict_typed(
        schema_version,
        node,
        REVEAL_TOP_SPLIT_HAND_GRAVEYARD_V1_KEYS,
        Some(("template_id", "reveal-top-split-hand-graveyard-v1")),
        "reveal-top-split-hand-graveyard-v1",
    )
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AnnouncedManaValueTargetV1FixedSagaFinalityHasteReanimationV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub card_program_admission: AnnouncedManaValueTargetV1FixedSagaFinalityHasteReanimationV1SpecCardProgramAdmission,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: AnnouncedManaValueTargetV1FixedSagaFinalityHasteReanimationV1SpecSourceSpan,
    pub template_id: String,
}

pub fn parse_announced_mana_value_target_v1_fixed_saga_finality_haste_reanimation_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AnnouncedManaValueTargetV1FixedSagaFinalityHasteReanimationV1Spec> {
    parse_strict_typed(
        schema_version,
        node,
        ANNOUNCED_MANA_VALUE_TARGET_V1_FIXED_SAGA_FINALITY_HASTE_REANIMATION_V1_KEYS,
        Some(("template_id", "announced-mana-value-target-v1+fixed-saga-finality-haste-reanimation-v1")),
        "announced-mana-value-target-v1+fixed-saga-finality-haste-reanimation-v1",
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn parses_singleton_batch_01() {
        let node = json!({"ability_id": "ab1", "cost_text": "{T}", "effect_text": "Add one mana of any color. Spend this mana only to cast a Dinosaur spell or activate an ability of a Dinosaur source.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 1}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 1, "W": 0}}, {"bundle": {"B": 1, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 1, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 1, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add one mana of any color. Spend this mana only to cast a Dinosaur spell or activate an ability of a Dinosaur source.", "sacrifice_source": false, "spend_restriction": "mana-restriction-v1|ability.subtypes_any=dinosaur|spell.subtypes_any=dinosaur", "tap_source": true});
        assert!(parse_mana_restriction_v1_ability_subtypes_any_dinosaur_spell_subtypes_any_dinosaur_spec(6, &node).is_ok(), "mana-restriction-v1|ability.subtypes_any=dinosaur|spell.subtypes_any=dinosaur should parse");
        let node = json!({"ability_id": "ab2", "cost_text": "{T}", "effect_text": "Add {R}, {W}, or {B}. Spend this mana only to cast a Knight or Equipment spell.", "life_payment": 0, "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 1, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 1}}, {"bundle": {"B": 1, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add {R}, {W}, or {B}. Spend this mana only to cast a Knight or Equipment spell.", "sacrifice_source": false, "spend_restriction": "mana-restriction-v1|spell.subtypes_any=equipment,knight", "tap_source": true});
        assert!(parse_mana_restriction_v1_spell_subtypes_any_equipment_knight_spec(6, &node).is_ok(), "mana-restriction-v1|spell.subtypes_any=equipment,knight should parse");
        let node = json!({"op": "foul_tongue_shriek_attacking_drain", "player": "$controller", "version": 1});
        assert!(parse_foul_tongue_shriek_attacking_drain_spec(6, &node).is_ok(), "foul_tongue_shriek_attacking_drain should parse");
        let node = json!({"amount": "$context.amount", "kind": "life_gain_equal_life_draw"});
        assert!(parse_life_gain_equal_life_draw_spec(6, &node).is_ok(), "life_gain_equal_life_draw should parse");
        let node = json!({"ability_id": "ab3", "cost_text": "{T}", "effect_text": "Add two mana of any one color. Spend this mana only to cast Mount or Vehicle spells.", "life_payment": 0, "line_index": 2, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 2}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 2, "W": 0}}, {"bundle": {"B": 2, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 2, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 2, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add two mana of any one color. Spend this mana only to cast Mount or Vehicle spells.", "sacrifice_source": false, "spend_restriction": "mana-restriction-v1|spell.subtypes_any=mount,vehicle", "tap_source": true});
        assert!(parse_mana_restriction_v1_spell_subtypes_any_mount_vehicle_spec(6, &node).is_ok(), "mana-restriction-v1|spell.subtypes_any=mount,vehicle should parse");
        let node = json!({"categories": ["permanent"], "count": 1, "types_any": ["artifact", "enchantment"], "up_to": 1, "x_mana_value_max": true, "zones": ["battlefield"]});
        assert!(parse_x_mana_value_max_spec(6, &node).is_ok(), "x_mana_value_max should parse");
    }

    #[test]
    fn parses_singleton_batch_02() {
        let node = json!({"ability_id": "ab2", "cost_text": "{T}", "effect_text": "Add one mana of any color. Spend this mana only to cast a Pilot or Vehicle spell.", "life_payment": 0, "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 1}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 1, "W": 0}}, {"bundle": {"B": 1, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 1, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 1, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add one mana of any color. Spend this mana only to cast a Pilot or Vehicle spell.", "sacrifice_source": false, "spend_restriction": "mana-restriction-v1|spell.subtypes_any=pilot,vehicle", "tap_source": true});
        assert!(parse_mana_restriction_v1_spell_subtypes_any_pilot_vehicle_spec(6, &node).is_ok(), "mana-restriction-v1|spell.subtypes_any=pilot,vehicle should parse");
        let node = json!({"ability_id": "ab2", "cost_text": "{T}", "effect_text": "Add one mana of any color. Spend this mana only to cast a Dragon creature spell.", "life_payment": 0, "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 1}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 1, "W": 0}}, {"bundle": {"B": 1, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 1, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 1, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add one mana of any color. Spend this mana only to cast a Dragon creature spell.", "sacrifice_source": false, "spend_restriction": "mana-restriction-v1|spell.creature_subtypes_any=dragon", "tap_source": true});
        assert!(parse_mana_restriction_v1_spell_creature_subtypes_any_dragon_spec(6, &node).is_ok(), "mana-restriction-v1|spell.creature_subtypes_any=dragon should parse");
        let node = json!({"amount": 2, "counter_name": null, "fact": "controller_largest_creature_type_group", "fact_parameter": null, "kind": "public_fact_at_least", "predicate": null, "quantity": null, "schema_version": 4});
        assert!(parse_controller_largest_creature_type_group_spec(6, &node).is_ok(), "controller_largest_creature_type_group should parse");
        let node = json!({"binding_id": "front:front:n1:scalar:x:81f98269476929127c72fcc9", "characteristic": null, "coefficient": 1, "counter_name": "rally", "history_fact": null, "kind": "scalar_effect_amount", "origin": "source_characteristic", "schema_version": 2});
        assert!(parse_rally_spec(6, &node).is_ok(), "rally should parse");
        let node = json!({"kind": "life_gain_capped_generic_draw", "limit": "$context.amount"});
        assert!(parse_life_gain_capped_generic_draw_spec(6, &node).is_ok(), "life_gain_capped_generic_draw should parse");
        let node = json!({"categories": ["player"], "count": 1, "excluded_player_seat": "$context.original_spell_caster", "zones": ["player"]});
        assert!(parse_excluded_player_seat_spec(6, &node).is_ok(), "excluded_player_seat should parse");
    }

    #[test]
    fn parses_singleton_batch_03() {
        let node = json!({"actor": "$controller", "attack_sacrifice_power_draw_toughness_loss": {"schema_version": 1}, "count": 1, "exclude_ref": "$source.zone_object", "op": "choose_cards_apnap", "players": ["$controller"], "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "prompt": "Choose another creature you control to sacrifice, or decline.", "then": "sacrifice", "zone": "battlefield"});
        assert!(parse_attack_sacrifice_power_draw_toughness_loss_spec(6, &node).is_ok(), "attack_sacrifice_power_draw_toughness_loss should parse");
        let node = json!({"amount": 1, "card": "$source.zone_object", "counter": "palliation", "op": "place_counters", "source": "$source"});
        assert!(parse_palliation_spec(6, &node).is_ok(), "palliation should parse");
        let node = json!({"count": {"maximum": 1, "minimum": 1}, "destination": "graveyard", "op": "search", "optional": false, "reveal": false, "schema_version": 27, "searching_player": "$controller", "selector": {"subtypes_any": ["dragon"], "types_any": ["artifact", "battle", "creature", "enchantment", "land", "planeswalker"]}, "shuffle_after": true, "zone": "library"});
        assert!(parse_optional_spec(6, &node).is_ok(), "optional should parse");
        let node = json!({"equipped_death_life_draw": 1, "op": "offer_optional_mana_payment", "player": "$controller", "schema_version": 2});
        assert!(parse_equipped_death_life_draw_spec(6, &node).is_ok(), "equipped_death_life_draw should parse");
        let node = json!({"bound": {"binding_id": null, "characteristic": "power", "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "source_characteristic", "schema_version": 1}, "count": {"maximum": null, "minimum": 0}, "destination": "battlefield", "op": "search", "reveal": false, "schema_version": 8, "selector": {"supertypes": ["basic"], "types": ["land"]}, "shuffle_after": true, "shuffle_before_placement": false, "zone": "library"});
        assert!(parse_bound_spec(6, &node).is_ok(), "bound should parse");
        let node = json!({"controller": "$controller", "depleted_pilot_counter_amount": {"binding_id": null, "characteristic": null, "coefficient": 1, "counter_name": "charge", "history_fact": null, "kind": "scalar_effect_amount", "origin": "source_characteristic", "schema_version": 2}, "op": "create_token_batch", "tokens": [{"characteristics": {"activated_ability_profile": "tap_sac_any_color_mana_v1", "display_text": "{T}, Sacrifice this token: Add one mana of any color.", "literal_token_name_version": 1, "type_line": "Token Artifact — Treasure"}, "name": "Treasure Token", "quantity": 1}, {"characteristics": {"ability_fragments": [{"kind": "crew_power_bonus", "value": {"amount": 2, "schema_version": 1}}], "colors": [], "literal_token_name_version": 1, "power": "1", "toughness": "1", "type_line": "Token Creature — Pilot"}, "name": "Pilot Token", "quantity": 1}]});
        assert!(parse_depleted_pilot_counter_amount_spec(6, &node).is_ok(), "depleted_pilot_counter_amount should parse");
    }

    #[test]
    fn parses_singleton_batch_04() {
        let node = json!({"ability_id": "ab2", "cost_text": "{T}, Pay 1 life", "effect_text": "Add two mana of any one color. Spend this mana only to cast spells you don't own.", "life_payment": 1, "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 2}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 2, "W": 0}}, {"bundle": {"B": 2, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 2, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 2, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}, Pay 1 life: Add two mana of any one color. Spend this mana only to cast spells you don't own.", "sacrifice_source": false, "spend_restriction": "nonowned_spell_only", "tap_source": true});
        assert!(parse_nonowned_spell_only_spec(6, &node).is_ok(), "nonowned_spell_only should parse");
        let node = json!({"op": "brynhildr_exile_top_for_lore_turn", "player": "$controller", "schema_version": 1});
        assert!(parse_brynhildr_exile_top_for_lore_turn_spec(6, &node).is_ok(), "brynhildr_exile_top_for_lore_turn should parse");
        let node = json!({"amount_spec": {"calculation": "multiply", "coefficient": 1, "minimum": null, "offset": 0, "quantity": null, "value_source": "cast_x"}, "counter_name": "gem", "event": "zone.change", "handler_id": "replacement.zone.dynamic-self-entry-counter.v1", "rule_id": "614.1c", "schema_version": 1});
        assert!(parse_gem_spec(6, &node).is_ok(), "gem should parse");
        let node = json!({"amount": 3, "counter_name": "feeding", "kind": "remove_source_counter", "predicate": null, "requirements": null, "schema_version": 4, "source_ref": "$source.zone_object"});
        assert!(parse_feeding_spec(6, &node).is_ok(), "feeding should parse");
        let node = json!({"op": "abzan_beastmaster_greatest_toughness_draw", "player": "$controller"});
        assert!(parse_abzan_beastmaster_greatest_toughness_draw_spec(6, &node).is_ok(), "abzan_beastmaster_greatest_toughness_draw should parse");
        let node = json!({"life_gained_pay_token": {"colors": ["B"], "controller": "$controller", "keywords": ["Flying"], "subtypes": ["Demon"]}, "life_gained_pay_token_version": 1, "op": "life_gained_pay_token"});
        assert!(parse_life_gained_pay_token_spec(6, &node).is_ok(), "life_gained_pay_token should parse");
    }

    #[test]
    fn parses_singleton_batch_05() {
        let node = json!({"controller": "$controller", "destination": "battlefield", "etb_mana_spent_return_version": 1, "max_mana_value_source": "self_entry_mana_spent_total", "op": "etb_mana_spent_graveyard_return", "permanent_only": true, "types_none": ["creature", "land"]});
        assert!(parse_etb_mana_spent_graveyard_return_spec(6, &node).is_ok(), "etb_mana_spent_graveyard_return should parse");
        let node = json!({"event": "characteristics.evaluate", "handler_id": "ability.static.opponent-venture-limit.v1", "schema_version": 1});
        assert!(parse_ability_static_opponent_venture_limit_v1_spec(6, &node).is_ok(), "ability.static.opponent-venture-limit.v1 should parse");
        let node = json!({"event": "cast.cost", "grant": {"cast_rider": "graveyard_exile", "origins": ["graveyard"], "predicates_any": [{"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": ["instant", "sorcery"], "zones": []}], "schema_version": 4, "source_scope": "command_unlimited", "without_mana_cost": false}, "handler_id": "permission.cast.command-graveyard-exile.v1", "requires_complete_card_program": true, "schema_version": 1});
        assert!(parse_permission_cast_command_graveyard_exile_v1_spec(6, &node).is_ok(), "permission.cast.command-graveyard-exile.v1 should parse");
        let node = json!({"condition": {"combat": true, "source_controller_relation": "any", "source_types_all": [], "target_controller_relation": "any", "target_kinds": ["player", "permanent"], "target_types_all": []}, "event": "damage", "handler_id": "replacement.damage.equipped_combat_double_dealt.v1", "modification": {"additional": 0, "multiplier": 2}, "schema_version": 1});
        assert!(parse_replacement_damage_equipped_combat_double_dealt_v1_spec(6, &node).is_ok(), "replacement.damage.equipped_combat_double_dealt.v1 should parse");
        let node = json!({"ability": {"ability_id": "ab2", "commander_entry_counters": true, "cost_text": "{1}, {T}", "effect_text": "Add one mana of any color in your commander's color identity. If you spend this mana to cast your commander, it enters with a number of additional +1/+1 counters on it equal to the number of times it's been cast from the command zone this game.", "life_payment": 0, "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0}, "oracle_line": "{1}, {T}: Add one mana of any color in your commander's color identity. If you spend this mana to cast your commander, it enters with a number of additional +1/+1 counters on it equal to the number of times it's been cast from the command zone this game.", "query": null, "relation": "commander_identity", "sacrifice_source": false, "selection": "choose_one", "tap_source": true}, "event": "activate", "handler_id": "ability.activated.mana.commander-entry-counters.v1", "schema_version": 1});
        assert!(parse_ability_activated_mana_commander_entry_counters_v1_spec(6, &node).is_ok(), "ability.activated.mana.commander-entry-counters.v1 should parse");
        let node = json!({"event": "spell.cast.demonstrate.grant", "grant": {"fragment": {"ability_id": "trigger:front:n1:granted", "event": "spell.cast", "label": "Demonstrate", "schema_version": 1, "semantic_key": "ac230b68-f945-4a1a-bd89-33e6d62e3c36:trigger:front:n1:granted"}}, "handler_id": "rule.spell.demonstrate.battlefield-grant.v1", "requires_complete_card_program": true, "schema_version": 1});
        assert!(parse_rule_spell_demonstrate_battlefield_grant_v1_spec(6, &node).is_ok(), "rule.spell.demonstrate.battlefield-grant.v1 should parse");
    }

    #[test]
    fn parses_singleton_batch_06() {
        let node = json!({"event": "characteristics.evaluate", "handler_id": "continuous.color.all-cards-spells-permanents-colorless.v1", "schema_version": 1});
        assert!(parse_continuous_color_all_cards_spells_permanents_colorless_v1_spec(6, &node).is_ok(), "continuous.color.all-cards-spells-permanents-colorless.v1 should parse");
        let node = json!({"event": "characteristics.evaluate", "handler_id": "continuous.ability.combat-counterpart-lifelink.v1", "schema_version": 1});
        assert!(parse_continuous_ability_combat_counterpart_lifelink_v1_spec(6, &node).is_ok(), "continuous.ability.combat-counterpart-lifelink.v1 should parse");
        let node = json!({"event": "spell.cast.ripple.grant", "grant": {"fragment": {"ability_id": "trigger:front:n1:granted", "event": "spell.cast", "label": "Ripple 4", "schema_version": 1, "semantic_key": "b2bd40a1-1857-4f4c-aed6-d4e224ac0ef7:trigger:front:n1:granted"}, "keyword_count": 4}, "handler_id": "rule.spell.ripple.battlefield-grant.v1", "requires_complete_card_program": true, "schema_version": 1});
        assert!(parse_rule_spell_ripple_battlefield_grant_v1_spec(6, &node).is_ok(), "rule.spell.ripple.battlefield-grant.v1 should parse");
        let node = json!({"event": "characteristics.evaluate", "fragment": {"kind": "crew_toughness_contribution", "value": {"saddle_mounts": false, "schema_version": 1}}, "handler_id": "ability.static.crew-toughness-contribution.v1", "schema_version": 1});
        assert!(parse_ability_static_crew_toughness_contribution_v1_spec(6, &node).is_ok(), "ability.static.crew-toughness-contribution.v1 should parse");
        let node = json!({"ability": {"ability_id": "ab2", "commander_type_scry": true, "cost_text": "{T}", "effect_text": "Add one mana of any color in your commander's color identity. When that mana is spent to cast a creature spell that shares a creature type with your commander, scry 1.", "life_payment": 0, "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "oracle_line": "{T}: Add one mana of any color in your commander's color identity. When that mana is spent to cast a creature spell that shares a creature type with your commander, scry 1.", "query": null, "relation": "commander_identity", "sacrifice_source": false, "selection": "choose_one", "tap_source": true}, "event": "activate", "handler_id": "ability.activated.mana.commander-type-scry.v1", "schema_version": 1});
        assert!(parse_ability_activated_mana_commander_type_scry_v1_spec(6, &node).is_ok(), "ability.activated.mana.commander-type-scry.v1 should parse");
    }

    #[test]
    fn parses_singleton_batch_07() {
        let node = json!({"cost_text": "{2}{R}", "event": "characteristics.evaluate", "handler_id": "continuous.ability.hand-warp-grant.v1", "predicates_any": [{"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["artifact"], "types_any": [], "zones": ["hand"]}, {"colors_all": ["R"], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["hand"]}], "schema_version": 1});
        assert!(parse_continuous_ability_hand_warp_grant_v1_spec(6, &node).is_ok(), "continuous.ability.hand-warp-grant.v1 should parse");
        let node = json!({"event": "characteristics.evaluate", "handler_id": "ability.static.story-dwarf-trigger-multiplier.v1", "schema_version": 1});
        assert!(parse_ability_static_story_dwarf_trigger_multiplier_v1_spec(6, &node).is_ok(), "ability.static.story-dwarf-trigger-multiplier.v1 should parse");
        let node = json!({"affected_player_relation": "controller", "event": "life.gain.permission", "handler_id": "life.total.prohibition.controller.v1", "schema_version": 1});
        assert!(parse_life_total_prohibition_controller_v1_spec(6, &node).is_ok(), "life.total.prohibition.controller.v1 should parse");
        let node = json!({"event": "continuous", "fragment": {"kind": "ward", "value": {"schema_version": 7, "waterbend_cost": 4}}, "handler_id": "ability.trigger.ward.fixed-waterbend.v1", "schema_version": 1});
        assert!(parse_ability_trigger_ward_fixed_waterbend_v1_spec(6, &node).is_ok(), "ability.trigger.ward.fixed-waterbend.v1 should parse");
        let node = json!({"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "fc02a7590230eeef45952741309c7440abb72e9438452055e4d2ab1e85e997fb", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "dependency_trust": "capability_closure_verified", "face_id": "front", "review_status": "capability_closure_verified", "semantic_hash": "fb3f27f95883304421f28eba32300df8e6a0db3dd5a2e6f874416045de1cf8e0", "source_oracle_hash": "c677f78db35331730067322ae87827b7d61aaea26de351967628f6bcce15fd5d", "source_rulings_hash": "75358072bbaa2af9a350959f52212c71f95baf71d30854b908d0a38770b9417c", "source_span": {"end": 236, "line": 2, "start": 48}, "template_id": "active-player-creature-power-prevent-combat-v1"});
        assert!(parse_active_player_creature_power_prevent_combat_v1_spec(6, &node).is_ok(), "active-player-creature-power-prevent-combat-v1 should parse");
    }

    #[test]
    fn parses_singleton_batch_08() {
        let node = json!({"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "d2d72025dd6111e3fd73bb766394a4d2ffd657c048fd41cb6a6b8616cfd67267", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "dependency_trust": "capability_closure_verified", "face_id": "front", "review_status": "capability_closure_verified", "semantic_hash": "7d18feb55d6bced46c193f5a300dbb84c975ecda08dbbd49085f68cf0eedcd14", "source_oracle_hash": "599f36667412961b52645055a39ef8b96983a08ff061d2bb17f3423858492fe3", "source_rulings_hash": "40c3127f002507d703fae56199538f649405460e94e533e5355cb813c954421b", "source_span": {"end": 110, "line": 1, "start": 0}, "template_id": "draw-exile-top-turn-play-v1"});
        assert!(parse_draw_exile_top_turn_play_v1_spec(6, &node).is_ok(), "draw-exile-top-turn-play-v1 should parse");
        let node = json!({"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "56d6f39d35aff62ac4d78bbabcba97612788e9bc78cb5e237f587e9fc9d1b784", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "dependency_trust": "capability_closure_verified", "face_id": "front", "review_status": "capability_closure_verified", "semantic_hash": "10820a484ae0cb88fba32fe9c4dfd4f98b9d704e2949b67c0b1d7f47d8dc683d", "source_oracle_hash": "298c319426d18eac425ce034ff1a098c3fcc2e459fda3e491c1db4f0dd45d689", "source_rulings_hash": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945", "source_span": {"end": 211, "line": 2, "start": 104}, "template_id": "off-turn-opponent-cast-elephant-v1"});
        assert!(parse_off_turn_opponent_cast_elephant_v1_spec(6, &node).is_ok(), "off-turn-opponent-cast-elephant-v1 should parse");
        let node = json!({"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "4f5ceb881b01bd01729be5999e238f3911b3e2b00a5c5b18e97362b091da3d4b", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "dependency_trust": "capability_closure_verified", "face_id": "front", "review_status": "capability_closure_verified", "semantic_hash": "dd3c580cc06fcfe202bf0cba580245c68d98170c4f9d579340ff3c162d3be896", "source_oracle_hash": "e88764bc575491a6be3f36bd8550f274c1b6591cfa3a65c4c04b354fe0224279", "source_rulings_hash": "2f4645137e5ce43e6532d3704244f43de091a61b7be5d7c53cb7ab503212c1f1", "source_span": {"end": 32, "line": 1, "start": 0}, "template_id": "destroy-target-permanent-v2-fixed-exactly-3-target-set-v1"});
        assert!(parse_destroy_target_permanent_v2_fixed_exactly_3_target_set_v1_spec(6, &node).is_ok(), "destroy-target-permanent-v2-fixed-exactly-3-target-set-v1 should parse");
        let node = json!({"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "76cd04154906ebaadfca622ac886ebde8a0bcee231329416ab3c20719a39d7a8", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "dependency_trust": "capability_closure_verified", "face_id": "front", "review_status": "capability_closure_verified", "semantic_hash": "de1178594ae93c57d1477ad0aaf547062534a99f17e014e2fdce218fec51127b", "source_oracle_hash": "f11615ae24978c0dd5c50a9583656f5df9b48c36662611fd500c68a30405bf1a", "source_rulings_hash": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945", "source_span": {"end": 211, "line": 2, "start": 7}, "template_id": "reveal-top-split-hand-graveyard-v1"});
        assert!(parse_reveal_top_split_hand_graveyard_v1_spec(6, &node).is_ok(), "reveal-top-split-hand-graveyard-v1 should parse");
        let node = json!({"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "1b61bd58a897984936971ac944f4b6b9297156808b52860733f9432c88e7b26c", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "card_program_admission": {"material_residual_count": 0, "oracle_ir_status": "exact", "schema_version": 1}, "dependency_trust": "capability_closure_verified", "face_id": "front", "review_status": "capability_closure_verified", "semantic_hash": "4d4ece860bf10b27d8b2cb6066eb6648c647fd2fced8ea7afc7f3b00c616b5b2", "source_oracle_hash": "d3acb7759b913f5e1eebe7bf8fb1abe9a3eaa3bfbb793475b34c03caeed71ca2", "source_rulings_hash": "6c607b1f94d9bdf62bae77130716856f49f0c3b1e0a65d5f7233fdd4bc58921d", "source_span": {"end": 287, "line": 2, "start": 95}, "template_id": "announced-mana-value-target-v1+fixed-saga-finality-haste-reanimation-v1"});
        assert!(parse_announced_mana_value_target_v1_fixed_saga_finality_haste_reanimation_v1_spec(6, &node).is_ok(), "announced-mana-value-target-v1+fixed-saga-finality-haste-reanimation-v1 should parse");
    }

    #[test]
    fn rejects_pre_v6_schema_version_for_all_45_specs() {
        assert!(parse_mana_restriction_v1_ability_subtypes_any_dinosaur_spell_subtypes_any_dinosaur_spec(5, &json!({"ability_id": "ab1", "cost_text": "{T}", "effect_text": "Add one mana of any color. Spend this mana only to cast a Dinosaur spell or activate an ability of a Dinosaur source.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 1}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 1, "W": 0}}, {"bundle": {"B": 1, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 1, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 1, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add one mana of any color. Spend this mana only to cast a Dinosaur spell or activate an ability of a Dinosaur source.", "sacrifice_source": false, "spend_restriction": "mana-restriction-v1|ability.subtypes_any=dinosaur|spell.subtypes_any=dinosaur", "tap_source": true})).is_err());
        assert!(parse_mana_restriction_v1_spell_subtypes_any_equipment_knight_spec(5, &json!({"ability_id": "ab2", "cost_text": "{T}", "effect_text": "Add {R}, {W}, or {B}. Spend this mana only to cast a Knight or Equipment spell.", "life_payment": 0, "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 1, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 1}}, {"bundle": {"B": 1, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add {R}, {W}, or {B}. Spend this mana only to cast a Knight or Equipment spell.", "sacrifice_source": false, "spend_restriction": "mana-restriction-v1|spell.subtypes_any=equipment,knight", "tap_source": true})).is_err());
        assert!(parse_foul_tongue_shriek_attacking_drain_spec(5, &json!({"op": "foul_tongue_shriek_attacking_drain", "player": "$controller", "version": 1})).is_err());
        assert!(parse_life_gain_equal_life_draw_spec(5, &json!({"amount": "$context.amount", "kind": "life_gain_equal_life_draw"})).is_err());
        assert!(parse_mana_restriction_v1_spell_subtypes_any_mount_vehicle_spec(5, &json!({"ability_id": "ab3", "cost_text": "{T}", "effect_text": "Add two mana of any one color. Spend this mana only to cast Mount or Vehicle spells.", "life_payment": 0, "line_index": 2, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 2}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 2, "W": 0}}, {"bundle": {"B": 2, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 2, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 2, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add two mana of any one color. Spend this mana only to cast Mount or Vehicle spells.", "sacrifice_source": false, "spend_restriction": "mana-restriction-v1|spell.subtypes_any=mount,vehicle", "tap_source": true})).is_err());
        assert!(parse_x_mana_value_max_spec(5, &json!({"categories": ["permanent"], "count": 1, "types_any": ["artifact", "enchantment"], "up_to": 1, "x_mana_value_max": true, "zones": ["battlefield"]})).is_err());
        assert!(parse_mana_restriction_v1_spell_subtypes_any_pilot_vehicle_spec(5, &json!({"ability_id": "ab2", "cost_text": "{T}", "effect_text": "Add one mana of any color. Spend this mana only to cast a Pilot or Vehicle spell.", "life_payment": 0, "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 1}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 1, "W": 0}}, {"bundle": {"B": 1, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 1, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 1, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add one mana of any color. Spend this mana only to cast a Pilot or Vehicle spell.", "sacrifice_source": false, "spend_restriction": "mana-restriction-v1|spell.subtypes_any=pilot,vehicle", "tap_source": true})).is_err());
        assert!(parse_mana_restriction_v1_spell_creature_subtypes_any_dragon_spec(5, &json!({"ability_id": "ab2", "cost_text": "{T}", "effect_text": "Add one mana of any color. Spend this mana only to cast a Dragon creature spell.", "life_payment": 0, "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 1}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 1, "W": 0}}, {"bundle": {"B": 1, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 1, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 1, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add one mana of any color. Spend this mana only to cast a Dragon creature spell.", "sacrifice_source": false, "spend_restriction": "mana-restriction-v1|spell.creature_subtypes_any=dragon", "tap_source": true})).is_err());
        assert!(parse_controller_largest_creature_type_group_spec(5, &json!({"amount": 2, "counter_name": null, "fact": "controller_largest_creature_type_group", "fact_parameter": null, "kind": "public_fact_at_least", "predicate": null, "quantity": null, "schema_version": 4})).is_err());
        assert!(parse_rally_spec(5, &json!({"binding_id": "front:front:n1:scalar:x:81f98269476929127c72fcc9", "characteristic": null, "coefficient": 1, "counter_name": "rally", "history_fact": null, "kind": "scalar_effect_amount", "origin": "source_characteristic", "schema_version": 2})).is_err());
        assert!(parse_life_gain_capped_generic_draw_spec(5, &json!({"kind": "life_gain_capped_generic_draw", "limit": "$context.amount"})).is_err());
        assert!(parse_excluded_player_seat_spec(5, &json!({"categories": ["player"], "count": 1, "excluded_player_seat": "$context.original_spell_caster", "zones": ["player"]})).is_err());
        assert!(parse_attack_sacrifice_power_draw_toughness_loss_spec(5, &json!({"actor": "$controller", "attack_sacrifice_power_draw_toughness_loss": {"schema_version": 1}, "count": 1, "exclude_ref": "$source.zone_object", "op": "choose_cards_apnap", "players": ["$controller"], "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "prompt": "Choose another creature you control to sacrifice, or decline.", "then": "sacrifice", "zone": "battlefield"})).is_err());
        assert!(parse_palliation_spec(5, &json!({"amount": 1, "card": "$source.zone_object", "counter": "palliation", "op": "place_counters", "source": "$source"})).is_err());
        assert!(parse_optional_spec(5, &json!({"count": {"maximum": 1, "minimum": 1}, "destination": "graveyard", "op": "search", "optional": false, "reveal": false, "schema_version": 27, "searching_player": "$controller", "selector": {"subtypes_any": ["dragon"], "types_any": ["artifact", "battle", "creature", "enchantment", "land", "planeswalker"]}, "shuffle_after": true, "zone": "library"})).is_err());
        assert!(parse_equipped_death_life_draw_spec(5, &json!({"equipped_death_life_draw": 1, "op": "offer_optional_mana_payment", "player": "$controller", "schema_version": 2})).is_err());
        assert!(parse_bound_spec(5, &json!({"bound": {"binding_id": null, "characteristic": "power", "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "source_characteristic", "schema_version": 1}, "count": {"maximum": null, "minimum": 0}, "destination": "battlefield", "op": "search", "reveal": false, "schema_version": 8, "selector": {"supertypes": ["basic"], "types": ["land"]}, "shuffle_after": true, "shuffle_before_placement": false, "zone": "library"})).is_err());
        assert!(parse_depleted_pilot_counter_amount_spec(5, &json!({"controller": "$controller", "depleted_pilot_counter_amount": {"binding_id": null, "characteristic": null, "coefficient": 1, "counter_name": "charge", "history_fact": null, "kind": "scalar_effect_amount", "origin": "source_characteristic", "schema_version": 2}, "op": "create_token_batch", "tokens": [{"characteristics": {"activated_ability_profile": "tap_sac_any_color_mana_v1", "display_text": "{T}, Sacrifice this token: Add one mana of any color.", "literal_token_name_version": 1, "type_line": "Token Artifact — Treasure"}, "name": "Treasure Token", "quantity": 1}, {"characteristics": {"ability_fragments": [{"kind": "crew_power_bonus", "value": {"amount": 2, "schema_version": 1}}], "colors": [], "literal_token_name_version": 1, "power": "1", "toughness": "1", "type_line": "Token Creature — Pilot"}, "name": "Pilot Token", "quantity": 1}]})).is_err());
        assert!(parse_nonowned_spell_only_spec(5, &json!({"ability_id": "ab2", "cost_text": "{T}, Pay 1 life", "effect_text": "Add two mana of any one color. Spend this mana only to cast spells you don't own.", "life_payment": 1, "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 2}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 2, "W": 0}}, {"bundle": {"B": 2, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 2, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 2, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}, Pay 1 life: Add two mana of any one color. Spend this mana only to cast spells you don't own.", "sacrifice_source": false, "spend_restriction": "nonowned_spell_only", "tap_source": true})).is_err());
        assert!(parse_brynhildr_exile_top_for_lore_turn_spec(5, &json!({"op": "brynhildr_exile_top_for_lore_turn", "player": "$controller", "schema_version": 1})).is_err());
        assert!(parse_gem_spec(5, &json!({"amount_spec": {"calculation": "multiply", "coefficient": 1, "minimum": null, "offset": 0, "quantity": null, "value_source": "cast_x"}, "counter_name": "gem", "event": "zone.change", "handler_id": "replacement.zone.dynamic-self-entry-counter.v1", "rule_id": "614.1c", "schema_version": 1})).is_err());
        assert!(parse_feeding_spec(5, &json!({"amount": 3, "counter_name": "feeding", "kind": "remove_source_counter", "predicate": null, "requirements": null, "schema_version": 4, "source_ref": "$source.zone_object"})).is_err());
        assert!(parse_abzan_beastmaster_greatest_toughness_draw_spec(5, &json!({"op": "abzan_beastmaster_greatest_toughness_draw", "player": "$controller"})).is_err());
        assert!(parse_life_gained_pay_token_spec(5, &json!({"life_gained_pay_token": {"colors": ["B"], "controller": "$controller", "keywords": ["Flying"], "subtypes": ["Demon"]}, "life_gained_pay_token_version": 1, "op": "life_gained_pay_token"})).is_err());
        assert!(parse_etb_mana_spent_graveyard_return_spec(5, &json!({"controller": "$controller", "destination": "battlefield", "etb_mana_spent_return_version": 1, "max_mana_value_source": "self_entry_mana_spent_total", "op": "etb_mana_spent_graveyard_return", "permanent_only": true, "types_none": ["creature", "land"]})).is_err());
        assert!(parse_ability_static_opponent_venture_limit_v1_spec(5, &json!({"event": "characteristics.evaluate", "handler_id": "ability.static.opponent-venture-limit.v1", "schema_version": 1})).is_err());
        assert!(parse_permission_cast_command_graveyard_exile_v1_spec(5, &json!({"event": "cast.cost", "grant": {"cast_rider": "graveyard_exile", "origins": ["graveyard"], "predicates_any": [{"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": ["instant", "sorcery"], "zones": []}], "schema_version": 4, "source_scope": "command_unlimited", "without_mana_cost": false}, "handler_id": "permission.cast.command-graveyard-exile.v1", "requires_complete_card_program": true, "schema_version": 1})).is_err());
        assert!(parse_replacement_damage_equipped_combat_double_dealt_v1_spec(5, &json!({"condition": {"combat": true, "source_controller_relation": "any", "source_types_all": [], "target_controller_relation": "any", "target_kinds": ["player", "permanent"], "target_types_all": []}, "event": "damage", "handler_id": "replacement.damage.equipped_combat_double_dealt.v1", "modification": {"additional": 0, "multiplier": 2}, "schema_version": 1})).is_err());
        assert!(parse_ability_activated_mana_commander_entry_counters_v1_spec(5, &json!({"ability": {"ability_id": "ab2", "commander_entry_counters": true, "cost_text": "{1}, {T}", "effect_text": "Add one mana of any color in your commander's color identity. If you spend this mana to cast your commander, it enters with a number of additional +1/+1 counters on it equal to the number of times it's been cast from the command zone this game.", "life_payment": 0, "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0}, "oracle_line": "{1}, {T}: Add one mana of any color in your commander's color identity. If you spend this mana to cast your commander, it enters with a number of additional +1/+1 counters on it equal to the number of times it's been cast from the command zone this game.", "query": null, "relation": "commander_identity", "sacrifice_source": false, "selection": "choose_one", "tap_source": true}, "event": "activate", "handler_id": "ability.activated.mana.commander-entry-counters.v1", "schema_version": 1})).is_err());
        assert!(parse_rule_spell_demonstrate_battlefield_grant_v1_spec(5, &json!({"event": "spell.cast.demonstrate.grant", "grant": {"fragment": {"ability_id": "trigger:front:n1:granted", "event": "spell.cast", "label": "Demonstrate", "schema_version": 1, "semantic_key": "ac230b68-f945-4a1a-bd89-33e6d62e3c36:trigger:front:n1:granted"}}, "handler_id": "rule.spell.demonstrate.battlefield-grant.v1", "requires_complete_card_program": true, "schema_version": 1})).is_err());
        assert!(parse_continuous_color_all_cards_spells_permanents_colorless_v1_spec(5, &json!({"event": "characteristics.evaluate", "handler_id": "continuous.color.all-cards-spells-permanents-colorless.v1", "schema_version": 1})).is_err());
        assert!(parse_continuous_ability_combat_counterpart_lifelink_v1_spec(5, &json!({"event": "characteristics.evaluate", "handler_id": "continuous.ability.combat-counterpart-lifelink.v1", "schema_version": 1})).is_err());
        assert!(parse_rule_spell_ripple_battlefield_grant_v1_spec(5, &json!({"event": "spell.cast.ripple.grant", "grant": {"fragment": {"ability_id": "trigger:front:n1:granted", "event": "spell.cast", "label": "Ripple 4", "schema_version": 1, "semantic_key": "b2bd40a1-1857-4f4c-aed6-d4e224ac0ef7:trigger:front:n1:granted"}, "keyword_count": 4}, "handler_id": "rule.spell.ripple.battlefield-grant.v1", "requires_complete_card_program": true, "schema_version": 1})).is_err());
        assert!(parse_ability_static_crew_toughness_contribution_v1_spec(5, &json!({"event": "characteristics.evaluate", "fragment": {"kind": "crew_toughness_contribution", "value": {"saddle_mounts": false, "schema_version": 1}}, "handler_id": "ability.static.crew-toughness-contribution.v1", "schema_version": 1})).is_err());
        assert!(parse_ability_activated_mana_commander_type_scry_v1_spec(5, &json!({"ability": {"ability_id": "ab2", "commander_type_scry": true, "cost_text": "{T}", "effect_text": "Add one mana of any color in your commander's color identity. When that mana is spent to cast a creature spell that shares a creature type with your commander, scry 1.", "life_payment": 0, "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "oracle_line": "{T}: Add one mana of any color in your commander's color identity. When that mana is spent to cast a creature spell that shares a creature type with your commander, scry 1.", "query": null, "relation": "commander_identity", "sacrifice_source": false, "selection": "choose_one", "tap_source": true}, "event": "activate", "handler_id": "ability.activated.mana.commander-type-scry.v1", "schema_version": 1})).is_err());
        assert!(parse_continuous_ability_hand_warp_grant_v1_spec(5, &json!({"cost_text": "{2}{R}", "event": "characteristics.evaluate", "handler_id": "continuous.ability.hand-warp-grant.v1", "predicates_any": [{"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["artifact"], "types_any": [], "zones": ["hand"]}, {"colors_all": ["R"], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["hand"]}], "schema_version": 1})).is_err());
        assert!(parse_ability_static_story_dwarf_trigger_multiplier_v1_spec(5, &json!({"event": "characteristics.evaluate", "handler_id": "ability.static.story-dwarf-trigger-multiplier.v1", "schema_version": 1})).is_err());
        assert!(parse_life_total_prohibition_controller_v1_spec(5, &json!({"affected_player_relation": "controller", "event": "life.gain.permission", "handler_id": "life.total.prohibition.controller.v1", "schema_version": 1})).is_err());
        assert!(parse_ability_trigger_ward_fixed_waterbend_v1_spec(5, &json!({"event": "continuous", "fragment": {"kind": "ward", "value": {"schema_version": 7, "waterbend_cost": 4}}, "handler_id": "ability.trigger.ward.fixed-waterbend.v1", "schema_version": 1})).is_err());
        assert!(parse_active_player_creature_power_prevent_combat_v1_spec(5, &json!({"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "fc02a7590230eeef45952741309c7440abb72e9438452055e4d2ab1e85e997fb", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "dependency_trust": "capability_closure_verified", "face_id": "front", "review_status": "capability_closure_verified", "semantic_hash": "fb3f27f95883304421f28eba32300df8e6a0db3dd5a2e6f874416045de1cf8e0", "source_oracle_hash": "c677f78db35331730067322ae87827b7d61aaea26de351967628f6bcce15fd5d", "source_rulings_hash": "75358072bbaa2af9a350959f52212c71f95baf71d30854b908d0a38770b9417c", "source_span": {"end": 236, "line": 2, "start": 48}, "template_id": "active-player-creature-power-prevent-combat-v1"})).is_err());
        assert!(parse_draw_exile_top_turn_play_v1_spec(5, &json!({"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "d2d72025dd6111e3fd73bb766394a4d2ffd657c048fd41cb6a6b8616cfd67267", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "dependency_trust": "capability_closure_verified", "face_id": "front", "review_status": "capability_closure_verified", "semantic_hash": "7d18feb55d6bced46c193f5a300dbb84c975ecda08dbbd49085f68cf0eedcd14", "source_oracle_hash": "599f36667412961b52645055a39ef8b96983a08ff061d2bb17f3423858492fe3", "source_rulings_hash": "40c3127f002507d703fae56199538f649405460e94e533e5355cb813c954421b", "source_span": {"end": 110, "line": 1, "start": 0}, "template_id": "draw-exile-top-turn-play-v1"})).is_err());
        assert!(parse_off_turn_opponent_cast_elephant_v1_spec(5, &json!({"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "56d6f39d35aff62ac4d78bbabcba97612788e9bc78cb5e237f587e9fc9d1b784", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "dependency_trust": "capability_closure_verified", "face_id": "front", "review_status": "capability_closure_verified", "semantic_hash": "10820a484ae0cb88fba32fe9c4dfd4f98b9d704e2949b67c0b1d7f47d8dc683d", "source_oracle_hash": "298c319426d18eac425ce034ff1a098c3fcc2e459fda3e491c1db4f0dd45d689", "source_rulings_hash": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945", "source_span": {"end": 211, "line": 2, "start": 104}, "template_id": "off-turn-opponent-cast-elephant-v1"})).is_err());
        assert!(parse_destroy_target_permanent_v2_fixed_exactly_3_target_set_v1_spec(5, &json!({"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "4f5ceb881b01bd01729be5999e238f3911b3e2b00a5c5b18e97362b091da3d4b", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "dependency_trust": "capability_closure_verified", "face_id": "front", "review_status": "capability_closure_verified", "semantic_hash": "dd3c580cc06fcfe202bf0cba580245c68d98170c4f9d579340ff3c162d3be896", "source_oracle_hash": "e88764bc575491a6be3f36bd8550f274c1b6591cfa3a65c4c04b354fe0224279", "source_rulings_hash": "2f4645137e5ce43e6532d3704244f43de091a61b7be5d7c53cb7ab503212c1f1", "source_span": {"end": 32, "line": 1, "start": 0}, "template_id": "destroy-target-permanent-v2-fixed-exactly-3-target-set-v1"})).is_err());
        assert!(parse_reveal_top_split_hand_graveyard_v1_spec(5, &json!({"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "76cd04154906ebaadfca622ac886ebde8a0bcee231329416ab3c20719a39d7a8", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "dependency_trust": "capability_closure_verified", "face_id": "front", "review_status": "capability_closure_verified", "semantic_hash": "de1178594ae93c57d1477ad0aaf547062534a99f17e014e2fdce218fec51127b", "source_oracle_hash": "f11615ae24978c0dd5c50a9583656f5df9b48c36662611fd500c68a30405bf1a", "source_rulings_hash": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945", "source_span": {"end": 211, "line": 2, "start": 7}, "template_id": "reveal-top-split-hand-graveyard-v1"})).is_err());
        assert!(parse_announced_mana_value_target_v1_fixed_saga_finality_haste_reanimation_v1_spec(5, &json!({"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "1b61bd58a897984936971ac944f4b6b9297156808b52860733f9432c88e7b26c", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "card_program_admission": {"material_residual_count": 0, "oracle_ir_status": "exact", "schema_version": 1}, "dependency_trust": "capability_closure_verified", "face_id": "front", "review_status": "capability_closure_verified", "semantic_hash": "4d4ece860bf10b27d8b2cb6066eb6648c647fd2fced8ea7afc7f3b00c616b5b2", "source_oracle_hash": "d3acb7759b913f5e1eebe7bf8fb1abe9a3eaa3bfbb793475b34c03caeed71ca2", "source_rulings_hash": "6c607b1f94d9bdf62bae77130716856f49f0c3b1e0a65d5f7233fdd4bc58921d", "source_span": {"end": 287, "line": 2, "start": 95}, "template_id": "announced-mana-value-target-v1+fixed-saga-finality-haste-reanimation-v1"})).is_err());
    }

    #[test]
    fn rejects_unknown_keys_for_all_45_specs() {
        assert!(parse_mana_restriction_v1_ability_subtypes_any_dinosaur_spell_subtypes_any_dinosaur_spec(6, &json!({"ability_id": "ab1", "cost_text": "{T}", "effect_text": "Add one mana of any color. Spend this mana only to cast a Dinosaur spell or activate an ability of a Dinosaur source.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 1}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 1, "W": 0}}, {"bundle": {"B": 1, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 1, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 1, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add one mana of any color. Spend this mana only to cast a Dinosaur spell or activate an ability of a Dinosaur source.", "sacrifice_source": false, "spend_restriction": "mana-restriction-v1|ability.subtypes_any=dinosaur|spell.subtypes_any=dinosaur", "tap_source": true, "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_mana_restriction_v1_spell_subtypes_any_equipment_knight_spec(6, &json!({"ability_id": "ab2", "cost_text": "{T}", "effect_text": "Add {R}, {W}, or {B}. Spend this mana only to cast a Knight or Equipment spell.", "life_payment": 0, "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 1, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 1}}, {"bundle": {"B": 1, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add {R}, {W}, or {B}. Spend this mana only to cast a Knight or Equipment spell.", "sacrifice_source": false, "spend_restriction": "mana-restriction-v1|spell.subtypes_any=equipment,knight", "tap_source": true, "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_foul_tongue_shriek_attacking_drain_spec(6, &json!({"op": "foul_tongue_shriek_attacking_drain", "player": "$controller", "version": 1, "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_life_gain_equal_life_draw_spec(6, &json!({"amount": "$context.amount", "kind": "life_gain_equal_life_draw", "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_mana_restriction_v1_spell_subtypes_any_mount_vehicle_spec(6, &json!({"ability_id": "ab3", "cost_text": "{T}", "effect_text": "Add two mana of any one color. Spend this mana only to cast Mount or Vehicle spells.", "life_payment": 0, "line_index": 2, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 2}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 2, "W": 0}}, {"bundle": {"B": 2, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 2, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 2, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add two mana of any one color. Spend this mana only to cast Mount or Vehicle spells.", "sacrifice_source": false, "spend_restriction": "mana-restriction-v1|spell.subtypes_any=mount,vehicle", "tap_source": true, "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_x_mana_value_max_spec(6, &json!({"categories": ["permanent"], "count": 1, "types_any": ["artifact", "enchantment"], "up_to": 1, "x_mana_value_max": true, "zones": ["battlefield"], "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_mana_restriction_v1_spell_subtypes_any_pilot_vehicle_spec(6, &json!({"ability_id": "ab2", "cost_text": "{T}", "effect_text": "Add one mana of any color. Spend this mana only to cast a Pilot or Vehicle spell.", "life_payment": 0, "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 1}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 1, "W": 0}}, {"bundle": {"B": 1, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 1, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 1, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add one mana of any color. Spend this mana only to cast a Pilot or Vehicle spell.", "sacrifice_source": false, "spend_restriction": "mana-restriction-v1|spell.subtypes_any=pilot,vehicle", "tap_source": true, "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_mana_restriction_v1_spell_creature_subtypes_any_dragon_spec(6, &json!({"ability_id": "ab2", "cost_text": "{T}", "effect_text": "Add one mana of any color. Spend this mana only to cast a Dragon creature spell.", "life_payment": 0, "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 1}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 1, "W": 0}}, {"bundle": {"B": 1, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 1, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 1, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}: Add one mana of any color. Spend this mana only to cast a Dragon creature spell.", "sacrifice_source": false, "spend_restriction": "mana-restriction-v1|spell.creature_subtypes_any=dragon", "tap_source": true, "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_controller_largest_creature_type_group_spec(6, &json!({"amount": 2, "counter_name": null, "fact": "controller_largest_creature_type_group", "fact_parameter": null, "kind": "public_fact_at_least", "predicate": null, "quantity": null, "schema_version": 4, "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_rally_spec(6, &json!({"binding_id": "front:front:n1:scalar:x:81f98269476929127c72fcc9", "characteristic": null, "coefficient": 1, "counter_name": "rally", "history_fact": null, "kind": "scalar_effect_amount", "origin": "source_characteristic", "schema_version": 2, "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_life_gain_capped_generic_draw_spec(6, &json!({"kind": "life_gain_capped_generic_draw", "limit": "$context.amount", "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_excluded_player_seat_spec(6, &json!({"categories": ["player"], "count": 1, "excluded_player_seat": "$context.original_spell_caster", "zones": ["player"], "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_attack_sacrifice_power_draw_toughness_loss_spec(6, &json!({"actor": "$controller", "attack_sacrifice_power_draw_toughness_loss": {"schema_version": 1}, "count": 1, "exclude_ref": "$source.zone_object", "op": "choose_cards_apnap", "players": ["$controller"], "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "prompt": "Choose another creature you control to sacrifice, or decline.", "then": "sacrifice", "zone": "battlefield", "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_palliation_spec(6, &json!({"amount": 1, "card": "$source.zone_object", "counter": "palliation", "op": "place_counters", "source": "$source", "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_optional_spec(6, &json!({"count": {"maximum": 1, "minimum": 1}, "destination": "graveyard", "op": "search", "optional": false, "reveal": false, "schema_version": 27, "searching_player": "$controller", "selector": {"subtypes_any": ["dragon"], "types_any": ["artifact", "battle", "creature", "enchantment", "land", "planeswalker"]}, "shuffle_after": true, "zone": "library", "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_equipped_death_life_draw_spec(6, &json!({"equipped_death_life_draw": 1, "op": "offer_optional_mana_payment", "player": "$controller", "schema_version": 2, "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_bound_spec(6, &json!({"bound": {"binding_id": null, "characteristic": "power", "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "source_characteristic", "schema_version": 1}, "count": {"maximum": null, "minimum": 0}, "destination": "battlefield", "op": "search", "reveal": false, "schema_version": 8, "selector": {"supertypes": ["basic"], "types": ["land"]}, "shuffle_after": true, "shuffle_before_placement": false, "zone": "library", "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_depleted_pilot_counter_amount_spec(6, &json!({"controller": "$controller", "depleted_pilot_counter_amount": {"binding_id": null, "characteristic": null, "coefficient": 1, "counter_name": "charge", "history_fact": null, "kind": "scalar_effect_amount", "origin": "source_characteristic", "schema_version": 2}, "op": "create_token_batch", "tokens": [{"characteristics": {"activated_ability_profile": "tap_sac_any_color_mana_v1", "display_text": "{T}, Sacrifice this token: Add one mana of any color.", "literal_token_name_version": 1, "type_line": "Token Artifact — Treasure"}, "name": "Treasure Token", "quantity": 1}, {"characteristics": {"ability_fragments": [{"kind": "crew_power_bonus", "value": {"amount": 2, "schema_version": 1}}], "colors": [], "literal_token_name_version": 1, "power": "1", "toughness": "1", "type_line": "Token Creature — Pilot"}, "name": "Pilot Token", "quantity": 1}], "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_nonowned_spell_only_spec(6, &json!({"ability_id": "ab2", "cost_text": "{T}, Pay 1 life", "effect_text": "Add two mana of any one color. Spend this mana only to cast spells you don't own.", "life_payment": 1, "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 2}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 2, "W": 0}}, {"bundle": {"B": 2, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 2, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 2, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}, Pay 1 life: Add two mana of any one color. Spend this mana only to cast spells you don't own.", "sacrifice_source": false, "spend_restriction": "nonowned_spell_only", "tap_source": true, "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_brynhildr_exile_top_for_lore_turn_spec(6, &json!({"op": "brynhildr_exile_top_for_lore_turn", "player": "$controller", "schema_version": 1, "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_gem_spec(6, &json!({"amount_spec": {"calculation": "multiply", "coefficient": 1, "minimum": null, "offset": 0, "quantity": null, "value_source": "cast_x"}, "counter_name": "gem", "event": "zone.change", "handler_id": "replacement.zone.dynamic-self-entry-counter.v1", "rule_id": "614.1c", "schema_version": 1, "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_feeding_spec(6, &json!({"amount": 3, "counter_name": "feeding", "kind": "remove_source_counter", "predicate": null, "requirements": null, "schema_version": 4, "source_ref": "$source.zone_object", "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_abzan_beastmaster_greatest_toughness_draw_spec(6, &json!({"op": "abzan_beastmaster_greatest_toughness_draw", "player": "$controller", "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_life_gained_pay_token_spec(6, &json!({"life_gained_pay_token": {"colors": ["B"], "controller": "$controller", "keywords": ["Flying"], "subtypes": ["Demon"]}, "life_gained_pay_token_version": 1, "op": "life_gained_pay_token", "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_etb_mana_spent_graveyard_return_spec(6, &json!({"controller": "$controller", "destination": "battlefield", "etb_mana_spent_return_version": 1, "max_mana_value_source": "self_entry_mana_spent_total", "op": "etb_mana_spent_graveyard_return", "permanent_only": true, "types_none": ["creature", "land"], "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_ability_static_opponent_venture_limit_v1_spec(6, &json!({"event": "characteristics.evaluate", "handler_id": "ability.static.opponent-venture-limit.v1", "schema_version": 1, "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_permission_cast_command_graveyard_exile_v1_spec(6, &json!({"event": "cast.cost", "grant": {"cast_rider": "graveyard_exile", "origins": ["graveyard"], "predicates_any": [{"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": ["instant", "sorcery"], "zones": []}], "schema_version": 4, "source_scope": "command_unlimited", "without_mana_cost": false}, "handler_id": "permission.cast.command-graveyard-exile.v1", "requires_complete_card_program": true, "schema_version": 1, "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_replacement_damage_equipped_combat_double_dealt_v1_spec(6, &json!({"condition": {"combat": true, "source_controller_relation": "any", "source_types_all": [], "target_controller_relation": "any", "target_kinds": ["player", "permanent"], "target_types_all": []}, "event": "damage", "handler_id": "replacement.damage.equipped_combat_double_dealt.v1", "modification": {"additional": 0, "multiplier": 2}, "schema_version": 1, "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_ability_activated_mana_commander_entry_counters_v1_spec(6, &json!({"ability": {"ability_id": "ab2", "commander_entry_counters": true, "cost_text": "{1}, {T}", "effect_text": "Add one mana of any color in your commander's color identity. If you spend this mana to cast your commander, it enters with a number of additional +1/+1 counters on it equal to the number of times it's been cast from the command zone this game.", "life_payment": 0, "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0}, "oracle_line": "{1}, {T}: Add one mana of any color in your commander's color identity. If you spend this mana to cast your commander, it enters with a number of additional +1/+1 counters on it equal to the number of times it's been cast from the command zone this game.", "query": null, "relation": "commander_identity", "sacrifice_source": false, "selection": "choose_one", "tap_source": true}, "event": "activate", "handler_id": "ability.activated.mana.commander-entry-counters.v1", "schema_version": 1, "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_rule_spell_demonstrate_battlefield_grant_v1_spec(6, &json!({"event": "spell.cast.demonstrate.grant", "grant": {"fragment": {"ability_id": "trigger:front:n1:granted", "event": "spell.cast", "label": "Demonstrate", "schema_version": 1, "semantic_key": "ac230b68-f945-4a1a-bd89-33e6d62e3c36:trigger:front:n1:granted"}}, "handler_id": "rule.spell.demonstrate.battlefield-grant.v1", "requires_complete_card_program": true, "schema_version": 1, "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_continuous_color_all_cards_spells_permanents_colorless_v1_spec(6, &json!({"event": "characteristics.evaluate", "handler_id": "continuous.color.all-cards-spells-permanents-colorless.v1", "schema_version": 1, "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_continuous_ability_combat_counterpart_lifelink_v1_spec(6, &json!({"event": "characteristics.evaluate", "handler_id": "continuous.ability.combat-counterpart-lifelink.v1", "schema_version": 1, "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_rule_spell_ripple_battlefield_grant_v1_spec(6, &json!({"event": "spell.cast.ripple.grant", "grant": {"fragment": {"ability_id": "trigger:front:n1:granted", "event": "spell.cast", "label": "Ripple 4", "schema_version": 1, "semantic_key": "b2bd40a1-1857-4f4c-aed6-d4e224ac0ef7:trigger:front:n1:granted"}, "keyword_count": 4}, "handler_id": "rule.spell.ripple.battlefield-grant.v1", "requires_complete_card_program": true, "schema_version": 1, "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_ability_static_crew_toughness_contribution_v1_spec(6, &json!({"event": "characteristics.evaluate", "fragment": {"kind": "crew_toughness_contribution", "value": {"saddle_mounts": false, "schema_version": 1}}, "handler_id": "ability.static.crew-toughness-contribution.v1", "schema_version": 1, "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_ability_activated_mana_commander_type_scry_v1_spec(6, &json!({"ability": {"ability_id": "ab2", "commander_type_scry": true, "cost_text": "{T}", "effect_text": "Add one mana of any color in your commander's color identity. When that mana is spent to cast a creature spell that shares a creature type with your commander, scry 1.", "life_payment": 0, "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "oracle_line": "{T}: Add one mana of any color in your commander's color identity. When that mana is spent to cast a creature spell that shares a creature type with your commander, scry 1.", "query": null, "relation": "commander_identity", "sacrifice_source": false, "selection": "choose_one", "tap_source": true}, "event": "activate", "handler_id": "ability.activated.mana.commander-type-scry.v1", "schema_version": 1, "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_continuous_ability_hand_warp_grant_v1_spec(6, &json!({"cost_text": "{2}{R}", "event": "characteristics.evaluate", "handler_id": "continuous.ability.hand-warp-grant.v1", "predicates_any": [{"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["artifact"], "types_any": [], "zones": ["hand"]}, {"colors_all": ["R"], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["hand"]}], "schema_version": 1, "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_ability_static_story_dwarf_trigger_multiplier_v1_spec(6, &json!({"event": "characteristics.evaluate", "handler_id": "ability.static.story-dwarf-trigger-multiplier.v1", "schema_version": 1, "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_life_total_prohibition_controller_v1_spec(6, &json!({"affected_player_relation": "controller", "event": "life.gain.permission", "handler_id": "life.total.prohibition.controller.v1", "schema_version": 1, "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_ability_trigger_ward_fixed_waterbend_v1_spec(6, &json!({"event": "continuous", "fragment": {"kind": "ward", "value": {"schema_version": 7, "waterbend_cost": 4}}, "handler_id": "ability.trigger.ward.fixed-waterbend.v1", "schema_version": 1, "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_active_player_creature_power_prevent_combat_v1_spec(6, &json!({"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "fc02a7590230eeef45952741309c7440abb72e9438452055e4d2ab1e85e997fb", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "dependency_trust": "capability_closure_verified", "face_id": "front", "review_status": "capability_closure_verified", "semantic_hash": "fb3f27f95883304421f28eba32300df8e6a0db3dd5a2e6f874416045de1cf8e0", "source_oracle_hash": "c677f78db35331730067322ae87827b7d61aaea26de351967628f6bcce15fd5d", "source_rulings_hash": "75358072bbaa2af9a350959f52212c71f95baf71d30854b908d0a38770b9417c", "source_span": {"end": 236, "line": 2, "start": 48}, "template_id": "active-player-creature-power-prevent-combat-v1", "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_draw_exile_top_turn_play_v1_spec(6, &json!({"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "d2d72025dd6111e3fd73bb766394a4d2ffd657c048fd41cb6a6b8616cfd67267", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "dependency_trust": "capability_closure_verified", "face_id": "front", "review_status": "capability_closure_verified", "semantic_hash": "7d18feb55d6bced46c193f5a300dbb84c975ecda08dbbd49085f68cf0eedcd14", "source_oracle_hash": "599f36667412961b52645055a39ef8b96983a08ff061d2bb17f3423858492fe3", "source_rulings_hash": "40c3127f002507d703fae56199538f649405460e94e533e5355cb813c954421b", "source_span": {"end": 110, "line": 1, "start": 0}, "template_id": "draw-exile-top-turn-play-v1", "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_off_turn_opponent_cast_elephant_v1_spec(6, &json!({"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "56d6f39d35aff62ac4d78bbabcba97612788e9bc78cb5e237f587e9fc9d1b784", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "dependency_trust": "capability_closure_verified", "face_id": "front", "review_status": "capability_closure_verified", "semantic_hash": "10820a484ae0cb88fba32fe9c4dfd4f98b9d704e2949b67c0b1d7f47d8dc683d", "source_oracle_hash": "298c319426d18eac425ce034ff1a098c3fcc2e459fda3e491c1db4f0dd45d689", "source_rulings_hash": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945", "source_span": {"end": 211, "line": 2, "start": 104}, "template_id": "off-turn-opponent-cast-elephant-v1", "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_destroy_target_permanent_v2_fixed_exactly_3_target_set_v1_spec(6, &json!({"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "4f5ceb881b01bd01729be5999e238f3911b3e2b00a5c5b18e97362b091da3d4b", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "dependency_trust": "capability_closure_verified", "face_id": "front", "review_status": "capability_closure_verified", "semantic_hash": "dd3c580cc06fcfe202bf0cba580245c68d98170c4f9d579340ff3c162d3be896", "source_oracle_hash": "e88764bc575491a6be3f36bd8550f274c1b6591cfa3a65c4c04b354fe0224279", "source_rulings_hash": "2f4645137e5ce43e6532d3704244f43de091a61b7be5d7c53cb7ab503212c1f1", "source_span": {"end": 32, "line": 1, "start": 0}, "template_id": "destroy-target-permanent-v2-fixed-exactly-3-target-set-v1", "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_reveal_top_split_hand_graveyard_v1_spec(6, &json!({"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "76cd04154906ebaadfca622ac886ebde8a0bcee231329416ab3c20719a39d7a8", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "dependency_trust": "capability_closure_verified", "face_id": "front", "review_status": "capability_closure_verified", "semantic_hash": "de1178594ae93c57d1477ad0aaf547062534a99f17e014e2fdce218fec51127b", "source_oracle_hash": "f11615ae24978c0dd5c50a9583656f5df9b48c36662611fd500c68a30405bf1a", "source_rulings_hash": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945", "source_span": {"end": 211, "line": 2, "start": 7}, "template_id": "reveal-top-split-hand-graveyard-v1", "__unexpected_w8t_field__": true})).is_err());
        assert!(parse_announced_mana_value_target_v1_fixed_saga_finality_haste_reanimation_v1_spec(6, &json!({"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "1b61bd58a897984936971ac944f4b6b9297156808b52860733f9432c88e7b26c", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "card_program_admission": {"material_residual_count": 0, "oracle_ir_status": "exact", "schema_version": 1}, "dependency_trust": "capability_closure_verified", "face_id": "front", "review_status": "capability_closure_verified", "semantic_hash": "4d4ece860bf10b27d8b2cb6066eb6648c647fd2fced8ea7afc7f3b00c616b5b2", "source_oracle_hash": "d3acb7759b913f5e1eebe7bf8fb1abe9a3eaa3bfbb793475b34c03caeed71ca2", "source_rulings_hash": "6c607b1f94d9bdf62bae77130716856f49f0c3b1e0a65d5f7233fdd4bc58921d", "source_span": {"end": 287, "line": 2, "start": 95}, "template_id": "announced-mana-value-target-v1+fixed-saga-finality-haste-reanimation-v1", "__unexpected_w8t_field__": true})).is_err());
    }
}
