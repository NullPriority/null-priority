//! W8_HOOKLIST:
//! Additive Wave 8T zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 06)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (non-`p2_`,
//! non-`card_level_only`) whose `oracle_id` begins with hex `e` or `f`, mined
//! from `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8t_20_bulk_2_9_06.json`).
//!
//! Covered families (45 total):
//!  1. `life` (e00f8d6b-5bb1-4625-9fa4-114cdc381bd4) -> `LifeSpec`
//!  2. `draw` (e017e323-e297-40de-bc77-dd49b610cf5a) -> `DrawSpec`
//!  3. `ability.static.query-characteristic-modifier.v1` (e08722b3-0f79-4c82-b298-603e04a37857) -> `AbilityStaticQueryCharacteristicModifierV1Spec`
//!  4. `retarget_stack_item` (e0aa6ce0-ca31-433b-ac6c-32b8675cdb71) -> `RetargetStackItemSpec`
//!  5. `activation.price.zero-cycling-alt-cost.v1` (e1b8a89a-b308-4fc5-ada7-61de6e21b7f9) -> `ActivationPriceZeroCyclingAltCostV1Spec`
//!  6. `continuous.characteristics.chosen-designation.v1` (e2ef3a24-9e78-47fc-9192-049aa0ddb7a0) -> `ContinuousCharacteristicsChosenDesignationV1Spec`
//!  7. `ability.activated.mana.selected-cost.v3` (e2f98813-4f39-4135-b05b-407e9eb797f6) -> `AbilityActivatedManaSelectedCostV3Spec`
//!  8. `prevention.damage.all.v1` (e31d4be7-cd24-4287-b8ca-66f8612731a6) -> `PreventionDamageAllV1Spec`
//!  9. `modification.cast-cost.self-public.v1` (e326b5a1-f8ce-471b-8663-ec1ba649b24f) -> `ModificationCastCostSelfPublicV1Spec`
//! 10. `ability.trigger.ward.v1` (e380e37d-926b-4a4b-a275-7844bf4956d5) -> `AbilityTriggerWardV1Spec`
//! 11. `ability.trigger.ward.fixed-blight.v1` (e3cd53c1-86bd-4177-adb0-a1fa693b44c6) -> `AbilityTriggerWardFixedBlightV1Spec`
//! 12. `prevention.damage.fixed-self-counter.v1` (e43e06fb-52b7-4f38-8fac-f31973b043f7) -> `PreventionDamageFixedSelfCounterV1Spec`
//! 13. `continuous.ability.hand-zone-cycling-grant.v1` (e445825a-e70e-4796-99be-4a7c4080b8cc) -> `ContinuousAbilityHandZoneCyclingGrantV1Spec`
//! 14. `ascend` (e45a1c99-a020-49ab-8971-35c6bcd096c8) -> `AscendSpec`
//! 15. `permission.action.source-graveyard-permanent-types.v1` (e4625704-1d52-44e4-804f-2f45644d76ac) -> `PermissionActionSourceGraveyardPermanentTypesV1Spec`
//! 16. `casting.alternative-cost.fixed-battlefield-grant.v1` (e4b3e0af-5caa-47c1-b5be-c56a875cbb15) -> `CastingAlternativeCostFixedBattlefieldGrantV1Spec`
//! 17. `populate` (e4ed7935-0263-4cde-8118-ac18fffce3ef) -> `PopulateSpec`
//! 18. `continuous.characteristics.conditional-creature-type-removal.v1` (e5912d21-e188-4b9e-8e92-a6e8196353c6) -> `ContinuousCharacteristicsConditionalCreatureTypeRemovalV1Spec`
//! 19. `casting.cost.offering.v1` (e75356a8-6268-4355-a0bd-114a5243d527) -> `CastingCostOfferingV1Spec`
//! 20. `replacement.zone.entry-designation.v1` (e7af31ff-fa1b-4225-b3bc-fde80ac72d0a) -> `ReplacementZoneEntryDesignationV1Spec`
//! 21. `permission.action.self-loyalty-instant.v1` (e802fb53-7cf5-46bc-8a0b-f99cf5c20f74) -> `PermissionActionSelfLoyaltyInstantV1Spec`
//! 22. `continuous.ability.linked-exile-activated.v1` (e8180024-1979-4677-9a0d-e08d4b7c825a) -> `ContinuousAbilityLinkedExileActivatedV1Spec`
//! 23. `ability.static.declaration-restriction-component.v1` (e844ded0-821a-4378-8f58-bf1e1c0269d5) -> `AbilityStaticDeclarationRestrictionComponentV1Spec`
//! 24. `mana` (e95f22dd-b89a-4836-86ad-5a9a1627af38) -> `ManaSpec`
//! 25. `continuous.characteristics.linked-exile-creature.v1` (ea86abfa-6cab-4ef0-8463-34136fc25b59) -> `ContinuousCharacteristicsLinkedExileCreatureV1Spec`
//! 26. `action.draw.reveal-first.v1` (eb44f5eb-1c6a-49f0-9751-23d167bf8288) -> `ActionDrawRevealFirstV1Spec`
//! 27. `move` (ebc1d343-26f1-4d85-ac3a-610da24c990e) -> `MoveSpec`
//! 28. `continuous.soulbond.paired-grant.v1` (ebef6d84-b724-4a84-bcde-8eb6dc06717d) -> `ContinuousSoulbondPairedGrantV1Spec`
//! 29. `counter_all_subtype` (ec1e69b1-f664-494b-8da2-c7199872b08b) -> `CounterAllSubtypeSpec`
//! 30. `rule.spell.cascade.battlefield-grant.v1` (ec726c54-987b-48ed-8ffa-ec73a5e35333) -> `RuleSpellCascadeBattlefieldGrantV1Spec`
//! 31. `continuous.characteristics.linked-exile-modifier.v1` (ec9c35f2-6a68-45e7-a86e-9f5af9fe28fc) -> `ContinuousCharacteristicsLinkedExileModifierV1Spec`
//! 32. `ability.activated.mana.storage-split.v1` (ecfbebc9-7fc7-474e-8c59-8ede800e082e) -> `AbilityActivatedManaStorageSplitV1Spec`
//! 33. `ability.trigger.ward.fixed-nonmana.v1` (ed43f1f9-ef96-47bc-8a54-e59154319f9d) -> `AbilityTriggerWardFixedNonmanaV1Spec`
//! 34. `permission.cast.classic-flash-cleanup.v1` (edc05b33-2bfa-4692-bb3b-26b7cf111ce8) -> `PermissionCastClassicFlashCleanupV1Spec`
//! 35. `permission.action.controlled-planeswalker-loyalty-twice.v1` (ee00a42d-6ee4-4e46-92d6-62e8e5910880) -> `PermissionActionControlledPlaneswalkerLoyaltyTwiceV1Spec`
//! 36. `ability.activated.mana.whole-hand-sacrifice.v9` (ee6099b0-fb1f-42f1-b862-7708c6e36d05) -> `AbilityActivatedManaWholeHandSacrificeV9Spec`
//! 37. `permission.action.mana-white-as-red.v1` (eea64b1f-d6a9-4f72-8612-efab4b124b63) -> `PermissionActionManaWhiteAsRedV1Spec`
//! 38. `casting.flashback.owned-commander-reduction.v1` (ef47c447-bd7f-43c6-b4db-4a848c39820c) -> `CastingFlashbackOwnedCommanderReductionV1Spec`
//! 39. `search_opp_lib_onto_bf` (f1c3d749-5cdb-4af2-967f-6413d6cb04fe) -> `SearchOppLibOntoBfSpec`
//! 40. `replacement.damage.redirect-to-equipped-creature.v1` (f2103ab8-a183-4db8-98dd-4146217b5125) -> `ReplacementDamageRedirectToEquippedCreatureV1Spec`
//! 41. `continuous.ability.owned-off-battlefield-flash.v1` (f2c9957e-d673-4b32-a201-811849c5de31) -> `ContinuousAbilityOwnedOffBattlefieldFlashV1Spec`
//! 42. `beam-me-up-fixed-mana-v1` (f4831eee-fef6-4fef-a174-400a25d0837d) -> `BeamMeUpFixedManaV1Spec`
//! 43. `permission.cast.source-once-own-turn.graveyard-exile.v1` (f5092c14-eec4-472c-999c-ba96c36b2fbb) -> `PermissionCastSourceOnceOwnTurnGraveyardExileV1Spec`
//! 44. `casting.kicker.fixed-mana.v1` (f509ac02-f22e-4d1a-9fe1-afa96dd7806d) -> `CastingKickerFixedManaV1Spec`
//! 45. `exile_opponents_graveyards_for_turn_cast` (f589e5ee-399c-4613-b7a2-9ab2866cc830) -> `ExileOpponentsGraveyardsForTurnCastSpec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero stub macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating on
//! every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_2_9_06;` alongside sibling `w8_*` modules.
//! 2. In opcode/handler dispatch when `ctx.schema_version >= 6`:
//!      - "life" => super::w8_bulk_2_9_06::parse_life_spec(ctx.schema_version, node)
//!      - "draw" => super::w8_bulk_2_9_06::parse_draw_spec(ctx.schema_version, node)
//!      - "ability.static.query-characteristic-modifier.v1" => super::w8_bulk_2_9_06::parse_ability_static_query_characteristic_modifier_v1_spec(ctx.schema_version, node)
//!      - "retarget_stack_item" => super::w8_bulk_2_9_06::parse_retarget_stack_item_spec(ctx.schema_version, node)
//!      - "activation.price.zero-cycling-alt-cost.v1" => super::w8_bulk_2_9_06::parse_activation_price_zero_cycling_alt_cost_v1_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.chosen-designation.v1" => super::w8_bulk_2_9_06::parse_continuous_characteristics_chosen_designation_v1_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.selected-cost.v3" => super::w8_bulk_2_9_06::parse_ability_activated_mana_selected_cost_v3_spec(ctx.schema_version, node)
//!      - "prevention.damage.all.v1" => super::w8_bulk_2_9_06::parse_prevention_damage_all_v1_spec(ctx.schema_version, node)
//!      - "modification.cast-cost.self-public.v1" => super::w8_bulk_2_9_06::parse_modification_cast_cost_self_public_v1_spec(ctx.schema_version, node)
//!      - "ability.trigger.ward.v1" => super::w8_bulk_2_9_06::parse_ability_trigger_ward_v1_spec(ctx.schema_version, node)
//!      - "ability.trigger.ward.fixed-blight.v1" => super::w8_bulk_2_9_06::parse_ability_trigger_ward_fixed_blight_v1_spec(ctx.schema_version, node)
//!      - "prevention.damage.fixed-self-counter.v1" => super::w8_bulk_2_9_06::parse_prevention_damage_fixed_self_counter_v1_spec(ctx.schema_version, node)
//!      - "continuous.ability.hand-zone-cycling-grant.v1" => super::w8_bulk_2_9_06::parse_continuous_ability_hand_zone_cycling_grant_v1_spec(ctx.schema_version, node)
//!      - "ascend" => super::w8_bulk_2_9_06::parse_ascend_spec(ctx.schema_version, node)
//!      - "permission.action.source-graveyard-permanent-types.v1" => super::w8_bulk_2_9_06::parse_permission_action_source_graveyard_permanent_types_v1_spec(ctx.schema_version, node)
//!      - "casting.alternative-cost.fixed-battlefield-grant.v1" => super::w8_bulk_2_9_06::parse_casting_alternative_cost_fixed_battlefield_grant_v1_spec(ctx.schema_version, node)
//!      - "populate" => super::w8_bulk_2_9_06::parse_populate_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.conditional-creature-type-removal.v1" => super::w8_bulk_2_9_06::parse_continuous_characteristics_conditional_creature_type_removal_v1_spec(ctx.schema_version, node)
//!      - "casting.cost.offering.v1" => super::w8_bulk_2_9_06::parse_casting_cost_offering_v1_spec(ctx.schema_version, node)
//!      - "replacement.zone.entry-designation.v1" => super::w8_bulk_2_9_06::parse_replacement_zone_entry_designation_v1_spec(ctx.schema_version, node)
//!      - "permission.action.self-loyalty-instant.v1" => super::w8_bulk_2_9_06::parse_permission_action_self_loyalty_instant_v1_spec(ctx.schema_version, node)
//!      - "continuous.ability.linked-exile-activated.v1" => super::w8_bulk_2_9_06::parse_continuous_ability_linked_exile_activated_v1_spec(ctx.schema_version, node)
//!      - "ability.static.declaration-restriction-component.v1" => super::w8_bulk_2_9_06::parse_ability_static_declaration_restriction_component_v1_spec(ctx.schema_version, node)
//!      - "mana" => super::w8_bulk_2_9_06::parse_mana_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.linked-exile-creature.v1" => super::w8_bulk_2_9_06::parse_continuous_characteristics_linked_exile_creature_v1_spec(ctx.schema_version, node)
//!      - "action.draw.reveal-first.v1" => super::w8_bulk_2_9_06::parse_action_draw_reveal_first_v1_spec(ctx.schema_version, node)
//!      - "move" => super::w8_bulk_2_9_06::parse_move_val_spec(ctx.schema_version, node)
//!      - "continuous.soulbond.paired-grant.v1" => super::w8_bulk_2_9_06::parse_continuous_soulbond_paired_grant_v1_spec(ctx.schema_version, node)
//!      - "counter_all_subtype" => super::w8_bulk_2_9_06::parse_counter_all_subtype_spec(ctx.schema_version, node)
//!      - "rule.spell.cascade.battlefield-grant.v1" => super::w8_bulk_2_9_06::parse_rule_spell_cascade_battlefield_grant_v1_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.linked-exile-modifier.v1" => super::w8_bulk_2_9_06::parse_continuous_characteristics_linked_exile_modifier_v1_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.storage-split.v1" => super::w8_bulk_2_9_06::parse_ability_activated_mana_storage_split_v1_spec(ctx.schema_version, node)
//!      - "ability.trigger.ward.fixed-nonmana.v1" => super::w8_bulk_2_9_06::parse_ability_trigger_ward_fixed_nonmana_v1_spec(ctx.schema_version, node)
//!      - "permission.cast.classic-flash-cleanup.v1" => super::w8_bulk_2_9_06::parse_permission_cast_classic_flash_cleanup_v1_spec(ctx.schema_version, node)
//!      - "permission.action.controlled-planeswalker-loyalty-twice.v1" => super::w8_bulk_2_9_06::parse_permission_action_controlled_planeswalker_loyalty_twice_v1_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.whole-hand-sacrifice.v9" => super::w8_bulk_2_9_06::parse_ability_activated_mana_whole_hand_sacrifice_v9_spec(ctx.schema_version, node)
//!      - "permission.action.mana-white-as-red.v1" => super::w8_bulk_2_9_06::parse_permission_action_mana_white_as_red_v1_spec(ctx.schema_version, node)
//!      - "casting.flashback.owned-commander-reduction.v1" => super::w8_bulk_2_9_06::parse_casting_flashback_owned_commander_reduction_v1_spec(ctx.schema_version, node)
//!      - "search_opp_lib_onto_bf" => super::w8_bulk_2_9_06::parse_search_opp_lib_onto_bf_spec(ctx.schema_version, node)
//!      - "replacement.damage.redirect-to-equipped-creature.v1" => super::w8_bulk_2_9_06::parse_replacement_damage_redirect_to_equipped_creature_v1_spec(ctx.schema_version, node)
//!      - "continuous.ability.owned-off-battlefield-flash.v1" => super::w8_bulk_2_9_06::parse_continuous_ability_owned_off_battlefield_flash_v1_spec(ctx.schema_version, node)
//!      - "beam-me-up-fixed-mana-v1" => super::w8_bulk_2_9_06::parse_beam_me_up_fixed_mana_v1_spec(ctx.schema_version, node)
//!      - "permission.cast.source-once-own-turn.graveyard-exile.v1" => super::w8_bulk_2_9_06::parse_permission_cast_source_once_own_turn_graveyard_exile_v1_spec(ctx.schema_version, node)
//!      - "casting.kicker.fixed-mana.v1" => super::w8_bulk_2_9_06::parse_casting_kicker_fixed_mana_v1_spec(ctx.schema_version, node)
//!      - "exile_opponents_graveyards_for_turn_cast" => super::w8_bulk_2_9_06::parse_exile_opponents_graveyards_for_turn_cast_spec(ctx.schema_version, node)

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_06_SCHEMA_VERSION: u16 = 6;

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_2_9_06_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_BULK_2_9_06_SCHEMA_VERSION}, got {schema_version}"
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
    expected_tag: (&str, &str),
    label: &str,
) -> LoweringResult<T> {
    require_schema_v6(schema_version, label)?;
    let map = expect_exact_object(value, expected_keys, label)?;
    let tag_val = map
        .get(expected_tag.0)
        .and_then(Value::as_str)
        .unwrap_or_default();
    if tag_val != expected_tag.1 {
        return Err(LoweringError::native(format!(
            "{label} expected {}={:?}, got {tag_val:?}",
            expected_tag.0, expected_tag.1
        )));
    }
    serde_json::from_value(value.clone())
        .map_err(|err| LoweringError::native(format!("{label} invalid payload: {err}")))
}

// Exact-key tables
const LIFE_KEYS: &[&str] = &["delta", "op", "player"];
const DRAW_KEYS: &[&str] = &["count", "op", "player", "private"];
const ABILITY_STATIC_QUERY_CHARACTERISTIC_MODIFIER_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const RETARGET_STACK_ITEM_KEYS: &[&str] = &["op", "optional", "recipient", "source_directed_redirect_version", "stack"];
const ACTIVATION_PRICE_ZERO_CYCLING_ALT_COST_V1_KEYS: &[&str] = &["condition", "event", "handler_id", "schema_version", "threshold"];
const CONTINUOUS_CHARACTERISTICS_CHOSEN_DESIGNATION_V1_KEYS: &[&str] = &["body", "designation", "event", "handler_id", "schema_version"];
const ABILITY_ACTIVATED_MANA_SELECTED_COST_V3_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const PREVENTION_DAMAGE_ALL_V1_KEYS: &[&str] = &["condition", "event", "handler_id", "modification", "schema_version"];
const MODIFICATION_CAST_COST_SELF_PUBLIC_V1_KEYS: &[&str] = &["event", "handler_id", "reduction", "schema_version"];
const ABILITY_TRIGGER_WARD_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const ABILITY_TRIGGER_WARD_FIXED_BLIGHT_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const PREVENTION_DAMAGE_FIXED_SELF_COUNTER_V1_KEYS: &[&str] = &["event", "handler_id", "require_counter", "schema_version"];
const CONTINUOUS_ABILITY_HAND_ZONE_CYCLING_GRANT_V1_KEYS: &[&str] = &["cost_text", "event", "handler_id", "predicate", "schema_version"];
const ASCEND_KEYS: &[&str] = &["op", "player"];
const PERMISSION_ACTION_SOURCE_GRAVEYARD_PERMANENT_TYPES_V1_KEYS: &[&str] = &["event", "grant", "handler_id", "requires_complete_card_program", "schema_version"];
const CASTING_ALTERNATIVE_COST_FIXED_BATTLEFIELD_GRANT_V1_KEYS: &[&str] = &["event", "grant", "handler_id", "requires_complete_card_program", "schema_version"];
const POPULATE_KEYS: &[&str] = &["op", "schema_version"];
const CONTINUOUS_CHARACTERISTICS_CONDITIONAL_CREATURE_TYPE_REMOVAL_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version", "source_condition"];
const CASTING_COST_OFFERING_V1_KEYS: &[&str] = &["event", "handler_id", "offering", "requires_complete_card_program", "schema_version"];
const REPLACEMENT_ZONE_ENTRY_DESIGNATION_V1_KEYS: &[&str] = &["designation", "event", "handler_id", "schema_version"];
const PERMISSION_ACTION_SELF_LOYALTY_INSTANT_V1_KEYS: &[&str] = &["event", "handler_id", "permission", "schema_version"];
const CONTINUOUS_ABILITY_LINKED_EXILE_ACTIVATED_V1_KEYS: &[&str] = &["binding_id", "event", "handler_id", "schema_version"];
const ABILITY_STATIC_DECLARATION_RESTRICTION_COMPONENT_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const MANA_KEYS: &[&str] = &["amount", "color", "op", "player", "source"];
const CONTINUOUS_CHARACTERISTICS_LINKED_EXILE_CREATURE_V1_KEYS: &[&str] = &["binding_id", "event", "handler_id", "schema_version"];
const ACTION_DRAW_REVEAL_FIRST_V1_KEYS: &[&str] = &["condition", "event", "handler_id", "reveal", "schema_version"];
const MOVE_VAL_KEYS: &[&str] = &["card", "destination", "op", "position"];
const CONTINUOUS_SOULBOND_PAIRED_GRANT_V1_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const COUNTER_ALL_SUBTYPE_KEYS: &[&str] = &["counter", "exclude_source", "op", "per_object_characteristic", "query", "query_counter_placement", "relation", "source"];
const RULE_SPELL_CASCADE_BATTLEFIELD_GRANT_V1_KEYS: &[&str] = &["event", "grant", "handler_id", "requires_complete_card_program", "schema_version"];
const CONTINUOUS_CHARACTERISTICS_LINKED_EXILE_MODIFIER_V1_KEYS: &[&str] = &["binding_id", "event", "handler_id", "schema_version", "scope"];
const ABILITY_ACTIVATED_MANA_STORAGE_SPLIT_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ABILITY_TRIGGER_WARD_FIXED_NONMANA_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const PERMISSION_CAST_CLASSIC_FLASH_CLEANUP_V1_KEYS: &[&str] = &["event", "handler_id", "permission", "schema_version"];
const PERMISSION_ACTION_CONTROLLED_PLANESWALKER_LOYALTY_TWICE_V1_KEYS: &[&str] = &["event", "handler_id", "permission", "schema_version"];
const ABILITY_ACTIVATED_MANA_WHOLE_HAND_SACRIFICE_V9_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const PERMISSION_ACTION_MANA_WHITE_AS_RED_V1_KEYS: &[&str] = &["event", "handler_id", "permission", "schema_version"];
const CASTING_FLASHBACK_OWNED_COMMANDER_REDUCTION_V1_KEYS: &[&str] = &["event", "flashback", "handler_id", "requires_complete_card_program", "schema_version"];
const SEARCH_OPP_LIB_ONTO_BF_KEYS: &[&str] = &["op", "search_opp_lib_onto_bf", "search_opp_lib_onto_bf_version"];
const REPLACEMENT_DAMAGE_REDIRECT_TO_EQUIPPED_CREATURE_V1_KEYS: &[&str] = &["condition", "event", "handler_id", "modification", "schema_version"];
const CONTINUOUS_ABILITY_OWNED_OFF_BATTLEFIELD_FLASH_V1_KEYS: &[&str] = &["event", "handler_id", "schema_version"];
const BEAM_ME_UP_FIXED_MANA_V1_KEYS: &[&str] = &["event", "fingerprint", "handler_id", "schema_version", "spec"];
const PERMISSION_CAST_SOURCE_ONCE_OWN_TURN_GRAVEYARD_EXILE_V1_KEYS: &[&str] = &["event", "grant", "handler_id", "requires_complete_card_program", "schema_version"];
const CASTING_KICKER_FIXED_MANA_V1_KEYS: &[&str] = &["event", "handler_id", "kicker", "requires_complete_card_program", "schema_version"];
const EXILE_OPPONENTS_GRAVEYARDS_FOR_TURN_CAST_KEYS: &[&str] = &["card", "exile_on_graveyard", "op", "player", "schema_version"];

// ---------------------------------------------------------------------------
// Typed Spec Structs & Strict Parsers (45 families)
// ---------------------------------------------------------------------------

//  1. `life` (e00f8d6b-5bb1-4625-9fa4-114cdc381bd4, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeSpec {
    pub delta: i64,
    pub op: String,
    pub player: Value,
}

pub fn parse_life_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<LifeSpec> {
    parse_strict_typed(
        schema_version,
        value,
        LIFE_KEYS,
        ("op", "life"),
        "life",
    )
}

//  2. `draw` (e017e323-e297-40de-bc77-dd49b610cf5a, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

pub fn parse_draw_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DrawSpec> {
    parse_strict_typed(
        schema_version,
        value,
        DRAW_KEYS,
        ("op", "draw"),
        "draw",
    )
}

//  3. `ability.static.query-characteristic-modifier.v1` (e08722b3-0f79-4c82-b298-603e04a37857, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticQueryCharacteristicModifierV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_query_characteristic_modifier_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticQueryCharacteristicModifierV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_STATIC_QUERY_CHARACTERISTIC_MODIFIER_V1_KEYS,
        ("handler_id", "ability.static.query-characteristic-modifier.v1"),
        "ability.static.query-characteristic-modifier.v1",
    )
}

//  4. `retarget_stack_item` (e0aa6ce0-ca31-433b-ac6c-32b8675cdb71, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RetargetStackItemSpec {
    pub op: String,
    pub optional: bool,
    pub recipient: String,
    pub source_directed_redirect_version: i64,
    pub stack: String,
}

pub fn parse_retarget_stack_item_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<RetargetStackItemSpec> {
    parse_strict_typed(
        schema_version,
        value,
        RETARGET_STACK_ITEM_KEYS,
        ("op", "retarget_stack_item"),
        "retarget_stack_item",
    )
}

//  5. `activation.price.zero-cycling-alt-cost.v1` (e1b8a89a-b308-4fc5-ada7-61de6e21b7f9, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationPriceZeroCyclingAltCostV1Spec {
    pub condition: String,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub threshold: i64,
}

pub fn parse_activation_price_zero_cycling_alt_cost_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationPriceZeroCyclingAltCostV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_PRICE_ZERO_CYCLING_ALT_COST_V1_KEYS,
        ("handler_id", "activation.price.zero-cycling-alt-cost.v1"),
        "activation.price.zero-cycling-alt-cost.v1",
    )
}

//  6. `continuous.characteristics.chosen-designation.v1` (e2ef3a24-9e78-47fc-9192-049aa0ddb7a0, `static:front:n3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsChosenDesignationV1Spec {
    pub body: Value,
    pub designation: String,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_continuous_characteristics_chosen_designation_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousCharacteristicsChosenDesignationV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CONTINUOUS_CHARACTERISTICS_CHOSEN_DESIGNATION_V1_KEYS,
        ("handler_id", "continuous.characteristics.chosen-designation.v1"),
        "continuous.characteristics.chosen-designation.v1",
    )
}

//  7. `ability.activated.mana.selected-cost.v3` (e2f98813-4f39-4135-b05b-407e9eb797f6, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaSelectedCostV3Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_activated_mana_selected_cost_v3_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedManaSelectedCostV3Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_ACTIVATED_MANA_SELECTED_COST_V3_KEYS,
        ("handler_id", "ability.activated.mana.selected-cost.v3"),
        "ability.activated.mana.selected-cost.v3",
    )
}

//  8. `prevention.damage.all.v1` (e31d4be7-cd24-4287-b8ca-66f8612731a6, `static:front:n3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PreventionDamageAllV1Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modification: Value,
    pub schema_version: i64,
}

pub fn parse_prevention_damage_all_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PreventionDamageAllV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        PREVENTION_DAMAGE_ALL_V1_KEYS,
        ("handler_id", "prevention.damage.all.v1"),
        "prevention.damage.all.v1",
    )
}

//  9. `modification.cast-cost.self-public.v1` (e326b5a1-f8ce-471b-8663-ec1ba649b24f, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostSelfPublicV1Spec {
    pub event: String,
    pub handler_id: String,
    pub reduction: Value,
    pub schema_version: i64,
}

pub fn parse_modification_cast_cost_self_public_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ModificationCastCostSelfPublicV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        MODIFICATION_CAST_COST_SELF_PUBLIC_V1_KEYS,
        ("handler_id", "modification.cast-cost.self-public.v1"),
        "modification.cast-cost.self-public.v1",
    )
}

// 10. `ability.trigger.ward.v1` (e380e37d-926b-4a4b-a275-7844bf4956d5, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityTriggerWardV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_trigger_ward_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityTriggerWardV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_TRIGGER_WARD_V1_KEYS,
        ("handler_id", "ability.trigger.ward.v1"),
        "ability.trigger.ward.v1",
    )
}

// 11. `ability.trigger.ward.fixed-blight.v1` (e3cd53c1-86bd-4177-adb0-a1fa693b44c6, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityTriggerWardFixedBlightV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_trigger_ward_fixed_blight_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityTriggerWardFixedBlightV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_TRIGGER_WARD_FIXED_BLIGHT_V1_KEYS,
        ("handler_id", "ability.trigger.ward.fixed-blight.v1"),
        "ability.trigger.ward.fixed-blight.v1",
    )
}

// 12. `prevention.damage.fixed-self-counter.v1` (e43e06fb-52b7-4f38-8fac-f31973b043f7, `static:front:n4`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PreventionDamageFixedSelfCounterV1Spec {
    pub event: String,
    pub handler_id: String,
    pub require_counter: bool,
    pub schema_version: i64,
}

pub fn parse_prevention_damage_fixed_self_counter_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PreventionDamageFixedSelfCounterV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        PREVENTION_DAMAGE_FIXED_SELF_COUNTER_V1_KEYS,
        ("handler_id", "prevention.damage.fixed-self-counter.v1"),
        "prevention.damage.fixed-self-counter.v1",
    )
}

// 13. `continuous.ability.hand-zone-cycling-grant.v1` (e445825a-e70e-4796-99be-4a7c4080b8cc, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityHandZoneCyclingGrantV1Spec {
    pub cost_text: String,
    pub event: String,
    pub handler_id: String,
    pub predicate: Value,
    pub schema_version: i64,
}

pub fn parse_continuous_ability_hand_zone_cycling_grant_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousAbilityHandZoneCyclingGrantV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CONTINUOUS_ABILITY_HAND_ZONE_CYCLING_GRANT_V1_KEYS,
        ("handler_id", "continuous.ability.hand-zone-cycling-grant.v1"),
        "continuous.ability.hand-zone-cycling-grant.v1",
    )
}

// 14. `ascend` (e45a1c99-a020-49ab-8971-35c6bcd096c8, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AscendSpec {
    pub op: String,
    pub player: String,
}

pub fn parse_ascend_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AscendSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ASCEND_KEYS,
        ("op", "ascend"),
        "ascend",
    )
}

// 15. `permission.action.source-graveyard-permanent-types.v1` (e4625704-1d52-44e4-804f-2f45644d76ac, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionActionSourceGraveyardPermanentTypesV1Spec {
    pub event: String,
    pub grant: Value,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_permission_action_source_graveyard_permanent_types_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PermissionActionSourceGraveyardPermanentTypesV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        PERMISSION_ACTION_SOURCE_GRAVEYARD_PERMANENT_TYPES_V1_KEYS,
        ("handler_id", "permission.action.source-graveyard-permanent-types.v1"),
        "permission.action.source-graveyard-permanent-types.v1",
    )
}

// 16. `casting.alternative-cost.fixed-battlefield-grant.v1` (e4b3e0af-5caa-47c1-b5be-c56a875cbb15, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingAlternativeCostFixedBattlefieldGrantV1Spec {
    pub event: String,
    pub grant: Value,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_casting_alternative_cost_fixed_battlefield_grant_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CastingAlternativeCostFixedBattlefieldGrantV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CASTING_ALTERNATIVE_COST_FIXED_BATTLEFIELD_GRANT_V1_KEYS,
        ("handler_id", "casting.alternative-cost.fixed-battlefield-grant.v1"),
        "casting.alternative-cost.fixed-battlefield-grant.v1",
    )
}

// 17. `populate` (e4ed7935-0263-4cde-8118-ac18fffce3ef, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PopulateSpec {
    pub op: String,
    pub schema_version: i64,
}

pub fn parse_populate_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PopulateSpec> {
    parse_strict_typed(
        schema_version,
        value,
        POPULATE_KEYS,
        ("op", "populate"),
        "populate",
    )
}

// 18. `continuous.characteristics.conditional-creature-type-removal.v1` (e5912d21-e188-4b9e-8e92-a6e8196353c6, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsConditionalCreatureTypeRemovalV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub source_condition: Value,
}

pub fn parse_continuous_characteristics_conditional_creature_type_removal_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousCharacteristicsConditionalCreatureTypeRemovalV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CONTINUOUS_CHARACTERISTICS_CONDITIONAL_CREATURE_TYPE_REMOVAL_V1_KEYS,
        ("handler_id", "continuous.characteristics.conditional-creature-type-removal.v1"),
        "continuous.characteristics.conditional-creature-type-removal.v1",
    )
}

// 19. `casting.cost.offering.v1` (e75356a8-6268-4355-a0bd-114a5243d527, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingCostOfferingV1Spec {
    pub event: String,
    pub handler_id: String,
    pub offering: Value,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_casting_cost_offering_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CastingCostOfferingV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CASTING_COST_OFFERING_V1_KEYS,
        ("handler_id", "casting.cost.offering.v1"),
        "casting.cost.offering.v1",
    )
}

// 20. `replacement.zone.entry-designation.v1` (e7af31ff-fa1b-4225-b3bc-fde80ac72d0a, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneEntryDesignationV1Spec {
    pub designation: String,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_replacement_zone_entry_designation_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReplacementZoneEntryDesignationV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        REPLACEMENT_ZONE_ENTRY_DESIGNATION_V1_KEYS,
        ("handler_id", "replacement.zone.entry-designation.v1"),
        "replacement.zone.entry-designation.v1",
    )
}

// 21. `permission.action.self-loyalty-instant.v1` (e802fb53-7cf5-46bc-8a0b-f99cf5c20f74, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionActionSelfLoyaltyInstantV1Spec {
    pub event: String,
    pub handler_id: String,
    pub permission: String,
    pub schema_version: i64,
}

pub fn parse_permission_action_self_loyalty_instant_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PermissionActionSelfLoyaltyInstantV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        PERMISSION_ACTION_SELF_LOYALTY_INSTANT_V1_KEYS,
        ("handler_id", "permission.action.self-loyalty-instant.v1"),
        "permission.action.self-loyalty-instant.v1",
    )
}

// 22. `continuous.ability.linked-exile-activated.v1` (e8180024-1979-4677-9a0d-e08d4b7c825a, `static:front:n3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityLinkedExileActivatedV1Spec {
    pub binding_id: String,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_continuous_ability_linked_exile_activated_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousAbilityLinkedExileActivatedV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CONTINUOUS_ABILITY_LINKED_EXILE_ACTIVATED_V1_KEYS,
        ("handler_id", "continuous.ability.linked-exile-activated.v1"),
        "continuous.ability.linked-exile-activated.v1",
    )
}

// 23. `ability.static.declaration-restriction-component.v1` (e844ded0-821a-4378-8f58-bf1e1c0269d5, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionComponentV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_declaration_restriction_component_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticDeclarationRestrictionComponentV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_STATIC_DECLARATION_RESTRICTION_COMPONENT_V1_KEYS,
        ("handler_id", "ability.static.declaration-restriction-component.v1"),
        "ability.static.declaration-restriction-component.v1",
    )
}

// 24. `mana` (e95f22dd-b89a-4836-86ad-5a9a1627af38, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaSpec {
    pub amount: i64,
    pub color: String,
    pub op: String,
    pub player: String,
    pub source: String,
}

pub fn parse_mana_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ManaSpec> {
    parse_strict_typed(
        schema_version,
        value,
        MANA_KEYS,
        ("op", "mana"),
        "mana",
    )
}

// 25. `continuous.characteristics.linked-exile-creature.v1` (ea86abfa-6cab-4ef0-8463-34136fc25b59, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsLinkedExileCreatureV1Spec {
    pub binding_id: String,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_continuous_characteristics_linked_exile_creature_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousCharacteristicsLinkedExileCreatureV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CONTINUOUS_CHARACTERISTICS_LINKED_EXILE_CREATURE_V1_KEYS,
        ("handler_id", "continuous.characteristics.linked-exile-creature.v1"),
        "continuous.characteristics.linked-exile-creature.v1",
    )
}

// 26. `action.draw.reveal-first.v1` (eb44f5eb-1c6a-49f0-9751-23d167bf8288, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActionDrawRevealFirstV1Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub reveal: Value,
    pub schema_version: i64,
}

pub fn parse_action_draw_reveal_first_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActionDrawRevealFirstV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTION_DRAW_REVEAL_FIRST_V1_KEYS,
        ("handler_id", "action.draw.reveal-first.v1"),
        "action.draw.reveal-first.v1",
    )
}

// 27. `move` (ebc1d343-26f1-4d85-ac3a-610da24c990e, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MoveSpec {
    pub card: String,
    pub destination: String,
    pub op: String,
    pub position: String,
}

pub fn parse_move_val_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<MoveSpec> {
    parse_strict_typed(
        schema_version,
        value,
        MOVE_VAL_KEYS,
        ("op", "move"),
        "move",
    )
}

// 28. `continuous.soulbond.paired-grant.v1` (ebef6d84-b724-4a84-bcde-8eb6dc06717d, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousSoulbondPairedGrantV1Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
}

pub fn parse_continuous_soulbond_paired_grant_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousSoulbondPairedGrantV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CONTINUOUS_SOULBOND_PAIRED_GRANT_V1_KEYS,
        ("handler_id", "continuous.soulbond.paired-grant.v1"),
        "continuous.soulbond.paired-grant.v1",
    )
}

// 29. `counter_all_subtype` (ec1e69b1-f664-494b-8da2-c7199872b08b, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterAllSubtypeSpec {
    pub counter: String,
    pub exclude_source: bool,
    pub op: String,
    pub per_object_characteristic: String,
    pub query: Value,
    pub query_counter_placement: i64,
    pub relation: String,
    pub source: String,
}

pub fn parse_counter_all_subtype_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CounterAllSubtypeSpec> {
    parse_strict_typed(
        schema_version,
        value,
        COUNTER_ALL_SUBTYPE_KEYS,
        ("op", "counter_all_subtype"),
        "counter_all_subtype",
    )
}

// 30. `rule.spell.cascade.battlefield-grant.v1` (ec726c54-987b-48ed-8ffa-ec73a5e35333, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RuleSpellCascadeBattlefieldGrantV1Spec {
    pub event: String,
    pub grant: Value,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_rule_spell_cascade_battlefield_grant_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<RuleSpellCascadeBattlefieldGrantV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        RULE_SPELL_CASCADE_BATTLEFIELD_GRANT_V1_KEYS,
        ("handler_id", "rule.spell.cascade.battlefield-grant.v1"),
        "rule.spell.cascade.battlefield-grant.v1",
    )
}

// 31. `continuous.characteristics.linked-exile-modifier.v1` (ec9c35f2-6a68-45e7-a86e-9f5af9fe28fc, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsLinkedExileModifierV1Spec {
    pub binding_id: String,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub scope: String,
}

pub fn parse_continuous_characteristics_linked_exile_modifier_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousCharacteristicsLinkedExileModifierV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CONTINUOUS_CHARACTERISTICS_LINKED_EXILE_MODIFIER_V1_KEYS,
        ("handler_id", "continuous.characteristics.linked-exile-modifier.v1"),
        "continuous.characteristics.linked-exile-modifier.v1",
    )
}

// 32. `ability.activated.mana.storage-split.v1` (ecfbebc9-7fc7-474e-8c59-8ede800e082e, `ability:ab3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaStorageSplitV1Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_activated_mana_storage_split_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedManaStorageSplitV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_ACTIVATED_MANA_STORAGE_SPLIT_V1_KEYS,
        ("handler_id", "ability.activated.mana.storage-split.v1"),
        "ability.activated.mana.storage-split.v1",
    )
}

// 33. `ability.trigger.ward.fixed-nonmana.v1` (ed43f1f9-ef96-47bc-8a54-e59154319f9d, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityTriggerWardFixedNonmanaV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_trigger_ward_fixed_nonmana_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityTriggerWardFixedNonmanaV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_TRIGGER_WARD_FIXED_NONMANA_V1_KEYS,
        ("handler_id", "ability.trigger.ward.fixed-nonmana.v1"),
        "ability.trigger.ward.fixed-nonmana.v1",
    )
}

// 34. `permission.cast.classic-flash-cleanup.v1` (edc05b33-2bfa-4692-bb3b-26b7cf111ce8, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionCastClassicFlashCleanupV1Spec {
    pub event: String,
    pub handler_id: String,
    pub permission: Value,
    pub schema_version: i64,
}

pub fn parse_permission_cast_classic_flash_cleanup_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PermissionCastClassicFlashCleanupV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        PERMISSION_CAST_CLASSIC_FLASH_CLEANUP_V1_KEYS,
        ("handler_id", "permission.cast.classic-flash-cleanup.v1"),
        "permission.cast.classic-flash-cleanup.v1",
    )
}

// 35. `permission.action.controlled-planeswalker-loyalty-twice.v1` (ee00a42d-6ee4-4e46-92d6-62e8e5910880, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionActionControlledPlaneswalkerLoyaltyTwiceV1Spec {
    pub event: String,
    pub handler_id: String,
    pub permission: String,
    pub schema_version: i64,
}

pub fn parse_permission_action_controlled_planeswalker_loyalty_twice_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PermissionActionControlledPlaneswalkerLoyaltyTwiceV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        PERMISSION_ACTION_CONTROLLED_PLANESWALKER_LOYALTY_TWICE_V1_KEYS,
        ("handler_id", "permission.action.controlled-planeswalker-loyalty-twice.v1"),
        "permission.action.controlled-planeswalker-loyalty-twice.v1",
    )
}

// 36. `ability.activated.mana.whole-hand-sacrifice.v9` (ee6099b0-fb1f-42f1-b862-7708c6e36d05, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaWholeHandSacrificeV9Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_activated_mana_whole_hand_sacrifice_v9_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedManaWholeHandSacrificeV9Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_ACTIVATED_MANA_WHOLE_HAND_SACRIFICE_V9_KEYS,
        ("handler_id", "ability.activated.mana.whole-hand-sacrifice.v9"),
        "ability.activated.mana.whole-hand-sacrifice.v9",
    )
}

// 37. `permission.action.mana-white-as-red.v1` (eea64b1f-d6a9-4f72-8612-efab4b124b63, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionActionManaWhiteAsRedV1Spec {
    pub event: String,
    pub handler_id: String,
    pub permission: String,
    pub schema_version: i64,
}

pub fn parse_permission_action_mana_white_as_red_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PermissionActionManaWhiteAsRedV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        PERMISSION_ACTION_MANA_WHITE_AS_RED_V1_KEYS,
        ("handler_id", "permission.action.mana-white-as-red.v1"),
        "permission.action.mana-white-as-red.v1",
    )
}

// 38. `casting.flashback.owned-commander-reduction.v1` (ef47c447-bd7f-43c6-b4db-4a848c39820c, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingFlashbackOwnedCommanderReductionV1Spec {
    pub event: String,
    pub flashback: Value,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_casting_flashback_owned_commander_reduction_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CastingFlashbackOwnedCommanderReductionV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CASTING_FLASHBACK_OWNED_COMMANDER_REDUCTION_V1_KEYS,
        ("handler_id", "casting.flashback.owned-commander-reduction.v1"),
        "casting.flashback.owned-commander-reduction.v1",
    )
}

// 39. `search_opp_lib_onto_bf` (f1c3d749-5cdb-4af2-967f-6413d6cb04fe, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchOppLibOntoBfSpec {
    pub op: String,
    pub search_opp_lib_onto_bf: Value,
    pub search_opp_lib_onto_bf_version: i64,
}

pub fn parse_search_opp_lib_onto_bf_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SearchOppLibOntoBfSpec> {
    parse_strict_typed(
        schema_version,
        value,
        SEARCH_OPP_LIB_ONTO_BF_KEYS,
        ("op", "search_opp_lib_onto_bf"),
        "search_opp_lib_onto_bf",
    )
}

// 40. `replacement.damage.redirect-to-equipped-creature.v1` (f2103ab8-a183-4db8-98dd-4146217b5125, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementDamageRedirectToEquippedCreatureV1Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modification: Value,
    pub schema_version: i64,
}

pub fn parse_replacement_damage_redirect_to_equipped_creature_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReplacementDamageRedirectToEquippedCreatureV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        REPLACEMENT_DAMAGE_REDIRECT_TO_EQUIPPED_CREATURE_V1_KEYS,
        ("handler_id", "replacement.damage.redirect-to-equipped-creature.v1"),
        "replacement.damage.redirect-to-equipped-creature.v1",
    )
}

// 41. `continuous.ability.owned-off-battlefield-flash.v1` (f2c9957e-d673-4b32-a201-811849c5de31, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityOwnedOffBattlefieldFlashV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_continuous_ability_owned_off_battlefield_flash_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousAbilityOwnedOffBattlefieldFlashV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CONTINUOUS_ABILITY_OWNED_OFF_BATTLEFIELD_FLASH_V1_KEYS,
        ("handler_id", "continuous.ability.owned-off-battlefield-flash.v1"),
        "continuous.ability.owned-off-battlefield-flash.v1",
    )
}

// 42. `beam-me-up-fixed-mana-v1` (f4831eee-fef6-4fef-a174-400a25d0837d, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BeamMeUpFixedManaV1Spec {
    pub event: String,
    pub fingerprint: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub spec: Value,
}

pub fn parse_beam_me_up_fixed_mana_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<BeamMeUpFixedManaV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        BEAM_ME_UP_FIXED_MANA_V1_KEYS,
        ("handler_id", "beam-me-up-fixed-mana-v1"),
        "beam-me-up-fixed-mana-v1",
    )
}

// 43. `permission.cast.source-once-own-turn.graveyard-exile.v1` (f5092c14-eec4-472c-999c-ba96c36b2fbb, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionCastSourceOnceOwnTurnGraveyardExileV1Spec {
    pub event: String,
    pub grant: Value,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_permission_cast_source_once_own_turn_graveyard_exile_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PermissionCastSourceOnceOwnTurnGraveyardExileV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        PERMISSION_CAST_SOURCE_ONCE_OWN_TURN_GRAVEYARD_EXILE_V1_KEYS,
        ("handler_id", "permission.cast.source-once-own-turn.graveyard-exile.v1"),
        "permission.cast.source-once-own-turn.graveyard-exile.v1",
    )
}

// 44. `casting.kicker.fixed-mana.v1` (f509ac02-f22e-4d1a-9fe1-afa96dd7806d, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingKickerFixedManaV1Spec {
    pub event: String,
    pub handler_id: String,
    pub kicker: Value,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_casting_kicker_fixed_mana_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CastingKickerFixedManaV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CASTING_KICKER_FIXED_MANA_V1_KEYS,
        ("handler_id", "casting.kicker.fixed-mana.v1"),
        "casting.kicker.fixed-mana.v1",
    )
}

// 45. `exile_opponents_graveyards_for_turn_cast` (f589e5ee-399c-4613-b7a2-9ab2866cc830, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileOpponentsGraveyardsForTurnCastSpec {
    pub card: String,
    pub exile_on_graveyard: bool,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

pub fn parse_exile_opponents_graveyards_for_turn_cast_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ExileOpponentsGraveyardsForTurnCastSpec> {
    parse_strict_typed(
        schema_version,
        value,
        EXILE_OPPONENTS_GRAVEYARDS_FOR_TURN_CAST_KEYS,
        ("op", "exile_opponents_graveyards_for_turn_cast"),
        "exile_opponents_graveyards_for_turn_cast",
    )
}

// ---------------------------------------------------------------------------
// Unified Dispatch Enum
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2906Spec {
    Life(LifeSpec),
    Draw(DrawSpec),
    AbilityStaticQueryCharacteristicModifierV1(AbilityStaticQueryCharacteristicModifierV1Spec),
    RetargetStackItem(RetargetStackItemSpec),
    ActivationPriceZeroCyclingAltCostV1(ActivationPriceZeroCyclingAltCostV1Spec),
    ContinuousCharacteristicsChosenDesignationV1(ContinuousCharacteristicsChosenDesignationV1Spec),
    AbilityActivatedManaSelectedCostV3(AbilityActivatedManaSelectedCostV3Spec),
    PreventionDamageAllV1(PreventionDamageAllV1Spec),
    ModificationCastCostSelfPublicV1(ModificationCastCostSelfPublicV1Spec),
    AbilityTriggerWardV1(AbilityTriggerWardV1Spec),
    AbilityTriggerWardFixedBlightV1(AbilityTriggerWardFixedBlightV1Spec),
    PreventionDamageFixedSelfCounterV1(PreventionDamageFixedSelfCounterV1Spec),
    ContinuousAbilityHandZoneCyclingGrantV1(ContinuousAbilityHandZoneCyclingGrantV1Spec),
    Ascend(AscendSpec),
    PermissionActionSourceGraveyardPermanentTypesV1(PermissionActionSourceGraveyardPermanentTypesV1Spec),
    CastingAlternativeCostFixedBattlefieldGrantV1(CastingAlternativeCostFixedBattlefieldGrantV1Spec),
    Populate(PopulateSpec),
    ContinuousCharacteristicsConditionalCreatureTypeRemovalV1(ContinuousCharacteristicsConditionalCreatureTypeRemovalV1Spec),
    CastingCostOfferingV1(CastingCostOfferingV1Spec),
    ReplacementZoneEntryDesignationV1(ReplacementZoneEntryDesignationV1Spec),
    PermissionActionSelfLoyaltyInstantV1(PermissionActionSelfLoyaltyInstantV1Spec),
    ContinuousAbilityLinkedExileActivatedV1(ContinuousAbilityLinkedExileActivatedV1Spec),
    AbilityStaticDeclarationRestrictionComponentV1(AbilityStaticDeclarationRestrictionComponentV1Spec),
    Mana(ManaSpec),
    ContinuousCharacteristicsLinkedExileCreatureV1(ContinuousCharacteristicsLinkedExileCreatureV1Spec),
    ActionDrawRevealFirstV1(ActionDrawRevealFirstV1Spec),
    Move(MoveSpec),
    ContinuousSoulbondPairedGrantV1(ContinuousSoulbondPairedGrantV1Spec),
    CounterAllSubtype(CounterAllSubtypeSpec),
    RuleSpellCascadeBattlefieldGrantV1(RuleSpellCascadeBattlefieldGrantV1Spec),
    ContinuousCharacteristicsLinkedExileModifierV1(ContinuousCharacteristicsLinkedExileModifierV1Spec),
    AbilityActivatedManaStorageSplitV1(AbilityActivatedManaStorageSplitV1Spec),
    AbilityTriggerWardFixedNonmanaV1(AbilityTriggerWardFixedNonmanaV1Spec),
    PermissionCastClassicFlashCleanupV1(PermissionCastClassicFlashCleanupV1Spec),
    PermissionActionControlledPlaneswalkerLoyaltyTwiceV1(PermissionActionControlledPlaneswalkerLoyaltyTwiceV1Spec),
    AbilityActivatedManaWholeHandSacrificeV9(AbilityActivatedManaWholeHandSacrificeV9Spec),
    PermissionActionManaWhiteAsRedV1(PermissionActionManaWhiteAsRedV1Spec),
    CastingFlashbackOwnedCommanderReductionV1(CastingFlashbackOwnedCommanderReductionV1Spec),
    SearchOppLibOntoBf(SearchOppLibOntoBfSpec),
    ReplacementDamageRedirectToEquippedCreatureV1(ReplacementDamageRedirectToEquippedCreatureV1Spec),
    ContinuousAbilityOwnedOffBattlefieldFlashV1(ContinuousAbilityOwnedOffBattlefieldFlashV1Spec),
    BeamMeUpFixedManaV1(BeamMeUpFixedManaV1Spec),
    PermissionCastSourceOnceOwnTurnGraveyardExileV1(PermissionCastSourceOnceOwnTurnGraveyardExileV1Spec),
    CastingKickerFixedManaV1(CastingKickerFixedManaV1Spec),
    ExileOpponentsGraveyardsForTurnCast(ExileOpponentsGraveyardsForTurnCastSpec),
}

pub fn dispatch_w8_bulk_2_9_06(
    schema_version: u16,
    key: &str,
    value: &Value,
) -> LoweringResult<Option<W8Bulk2906Spec>> {
    require_schema_v6(schema_version, key)?;
    let parsed = match key {
        "life" => W8Bulk2906Spec::Life(parse_life_spec(schema_version, value)?),
        "draw" => W8Bulk2906Spec::Draw(parse_draw_spec(schema_version, value)?),
        "ability.static.query-characteristic-modifier.v1" => W8Bulk2906Spec::AbilityStaticQueryCharacteristicModifierV1(parse_ability_static_query_characteristic_modifier_v1_spec(schema_version, value)?),
        "retarget_stack_item" => W8Bulk2906Spec::RetargetStackItem(parse_retarget_stack_item_spec(schema_version, value)?),
        "activation.price.zero-cycling-alt-cost.v1" => W8Bulk2906Spec::ActivationPriceZeroCyclingAltCostV1(parse_activation_price_zero_cycling_alt_cost_v1_spec(schema_version, value)?),
        "continuous.characteristics.chosen-designation.v1" => W8Bulk2906Spec::ContinuousCharacteristicsChosenDesignationV1(parse_continuous_characteristics_chosen_designation_v1_spec(schema_version, value)?),
        "ability.activated.mana.selected-cost.v3" => W8Bulk2906Spec::AbilityActivatedManaSelectedCostV3(parse_ability_activated_mana_selected_cost_v3_spec(schema_version, value)?),
        "prevention.damage.all.v1" => W8Bulk2906Spec::PreventionDamageAllV1(parse_prevention_damage_all_v1_spec(schema_version, value)?),
        "modification.cast-cost.self-public.v1" => W8Bulk2906Spec::ModificationCastCostSelfPublicV1(parse_modification_cast_cost_self_public_v1_spec(schema_version, value)?),
        "ability.trigger.ward.v1" => W8Bulk2906Spec::AbilityTriggerWardV1(parse_ability_trigger_ward_v1_spec(schema_version, value)?),
        "ability.trigger.ward.fixed-blight.v1" => W8Bulk2906Spec::AbilityTriggerWardFixedBlightV1(parse_ability_trigger_ward_fixed_blight_v1_spec(schema_version, value)?),
        "prevention.damage.fixed-self-counter.v1" => W8Bulk2906Spec::PreventionDamageFixedSelfCounterV1(parse_prevention_damage_fixed_self_counter_v1_spec(schema_version, value)?),
        "continuous.ability.hand-zone-cycling-grant.v1" => W8Bulk2906Spec::ContinuousAbilityHandZoneCyclingGrantV1(parse_continuous_ability_hand_zone_cycling_grant_v1_spec(schema_version, value)?),
        "ascend" => W8Bulk2906Spec::Ascend(parse_ascend_spec(schema_version, value)?),
        "permission.action.source-graveyard-permanent-types.v1" => W8Bulk2906Spec::PermissionActionSourceGraveyardPermanentTypesV1(parse_permission_action_source_graveyard_permanent_types_v1_spec(schema_version, value)?),
        "casting.alternative-cost.fixed-battlefield-grant.v1" => W8Bulk2906Spec::CastingAlternativeCostFixedBattlefieldGrantV1(parse_casting_alternative_cost_fixed_battlefield_grant_v1_spec(schema_version, value)?),
        "populate" => W8Bulk2906Spec::Populate(parse_populate_spec(schema_version, value)?),
        "continuous.characteristics.conditional-creature-type-removal.v1" => W8Bulk2906Spec::ContinuousCharacteristicsConditionalCreatureTypeRemovalV1(parse_continuous_characteristics_conditional_creature_type_removal_v1_spec(schema_version, value)?),
        "casting.cost.offering.v1" => W8Bulk2906Spec::CastingCostOfferingV1(parse_casting_cost_offering_v1_spec(schema_version, value)?),
        "replacement.zone.entry-designation.v1" => W8Bulk2906Spec::ReplacementZoneEntryDesignationV1(parse_replacement_zone_entry_designation_v1_spec(schema_version, value)?),
        "permission.action.self-loyalty-instant.v1" => W8Bulk2906Spec::PermissionActionSelfLoyaltyInstantV1(parse_permission_action_self_loyalty_instant_v1_spec(schema_version, value)?),
        "continuous.ability.linked-exile-activated.v1" => W8Bulk2906Spec::ContinuousAbilityLinkedExileActivatedV1(parse_continuous_ability_linked_exile_activated_v1_spec(schema_version, value)?),
        "ability.static.declaration-restriction-component.v1" => W8Bulk2906Spec::AbilityStaticDeclarationRestrictionComponentV1(parse_ability_static_declaration_restriction_component_v1_spec(schema_version, value)?),
        "mana" => W8Bulk2906Spec::Mana(parse_mana_spec(schema_version, value)?),
        "continuous.characteristics.linked-exile-creature.v1" => W8Bulk2906Spec::ContinuousCharacteristicsLinkedExileCreatureV1(parse_continuous_characteristics_linked_exile_creature_v1_spec(schema_version, value)?),
        "action.draw.reveal-first.v1" => W8Bulk2906Spec::ActionDrawRevealFirstV1(parse_action_draw_reveal_first_v1_spec(schema_version, value)?),
        "move" => W8Bulk2906Spec::Move(parse_move_val_spec(schema_version, value)?),
        "continuous.soulbond.paired-grant.v1" => W8Bulk2906Spec::ContinuousSoulbondPairedGrantV1(parse_continuous_soulbond_paired_grant_v1_spec(schema_version, value)?),
        "counter_all_subtype" => W8Bulk2906Spec::CounterAllSubtype(parse_counter_all_subtype_spec(schema_version, value)?),
        "rule.spell.cascade.battlefield-grant.v1" => W8Bulk2906Spec::RuleSpellCascadeBattlefieldGrantV1(parse_rule_spell_cascade_battlefield_grant_v1_spec(schema_version, value)?),
        "continuous.characteristics.linked-exile-modifier.v1" => W8Bulk2906Spec::ContinuousCharacteristicsLinkedExileModifierV1(parse_continuous_characteristics_linked_exile_modifier_v1_spec(schema_version, value)?),
        "ability.activated.mana.storage-split.v1" => W8Bulk2906Spec::AbilityActivatedManaStorageSplitV1(parse_ability_activated_mana_storage_split_v1_spec(schema_version, value)?),
        "ability.trigger.ward.fixed-nonmana.v1" => W8Bulk2906Spec::AbilityTriggerWardFixedNonmanaV1(parse_ability_trigger_ward_fixed_nonmana_v1_spec(schema_version, value)?),
        "permission.cast.classic-flash-cleanup.v1" => W8Bulk2906Spec::PermissionCastClassicFlashCleanupV1(parse_permission_cast_classic_flash_cleanup_v1_spec(schema_version, value)?),
        "permission.action.controlled-planeswalker-loyalty-twice.v1" => W8Bulk2906Spec::PermissionActionControlledPlaneswalkerLoyaltyTwiceV1(parse_permission_action_controlled_planeswalker_loyalty_twice_v1_spec(schema_version, value)?),
        "ability.activated.mana.whole-hand-sacrifice.v9" => W8Bulk2906Spec::AbilityActivatedManaWholeHandSacrificeV9(parse_ability_activated_mana_whole_hand_sacrifice_v9_spec(schema_version, value)?),
        "permission.action.mana-white-as-red.v1" => W8Bulk2906Spec::PermissionActionManaWhiteAsRedV1(parse_permission_action_mana_white_as_red_v1_spec(schema_version, value)?),
        "casting.flashback.owned-commander-reduction.v1" => W8Bulk2906Spec::CastingFlashbackOwnedCommanderReductionV1(parse_casting_flashback_owned_commander_reduction_v1_spec(schema_version, value)?),
        "search_opp_lib_onto_bf" => W8Bulk2906Spec::SearchOppLibOntoBf(parse_search_opp_lib_onto_bf_spec(schema_version, value)?),
        "replacement.damage.redirect-to-equipped-creature.v1" => W8Bulk2906Spec::ReplacementDamageRedirectToEquippedCreatureV1(parse_replacement_damage_redirect_to_equipped_creature_v1_spec(schema_version, value)?),
        "continuous.ability.owned-off-battlefield-flash.v1" => W8Bulk2906Spec::ContinuousAbilityOwnedOffBattlefieldFlashV1(parse_continuous_ability_owned_off_battlefield_flash_v1_spec(schema_version, value)?),
        "beam-me-up-fixed-mana-v1" => W8Bulk2906Spec::BeamMeUpFixedManaV1(parse_beam_me_up_fixed_mana_v1_spec(schema_version, value)?),
        "permission.cast.source-once-own-turn.graveyard-exile.v1" => W8Bulk2906Spec::PermissionCastSourceOnceOwnTurnGraveyardExileV1(parse_permission_cast_source_once_own_turn_graveyard_exile_v1_spec(schema_version, value)?),
        "casting.kicker.fixed-mana.v1" => W8Bulk2906Spec::CastingKickerFixedManaV1(parse_casting_kicker_fixed_mana_v1_spec(schema_version, value)?),
        "exile_opponents_graveyards_for_turn_cast" => W8Bulk2906Spec::ExileOpponentsGraveyardsForTurnCast(parse_exile_opponents_graveyards_for_turn_cast_spec(schema_version, value)?),
        _ => return Ok(None),
    };
    Ok(Some(parsed))
}

// ---------------------------------------------------------------------------
// Unit Tests (10 tests covering all 45 families & fail-closed invariants)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn sample_payload(raw: &str) -> Value {
        serde_json::from_str(raw).expect("valid embedded sample JSON")
    }

    #[test]
    fn rejects_schema_version_below_6() {
        let payload = sample_payload(r##"{"delta": 1, "op": "life", "player": {"kind": "occurrence_controller_information", "schema_version": 1}}"##);
        assert!(parse_life_spec(5, &payload).is_err());
        assert!(dispatch_w8_bulk_2_9_06(0, "life", &payload).is_err());
    }

    #[test]
    fn has_exact_keys_checks_exact_arity_and_membership() {
        let exact: Map<String, Value> = serde_json::from_value(json!({"a": 1, "b": 2})).unwrap();
        assert!(has_exact_keys(&exact, &["a", "b"]));
        assert!(!has_exact_keys(&exact, &["a"]));
        assert!(!has_exact_keys(&exact, &["a", "c"]));
        assert!(!has_exact_keys(&exact, &["a", "b", "c"]));
    }

    #[test]
    fn rejects_unknown_extra_field() {
        let mut payload = sample_payload(r##"{"delta": 1, "op": "life", "player": {"kind": "occurrence_controller_information", "schema_version": 1}}"##);
        payload.as_object_mut().unwrap().insert("__unexpected__".to_string(), json!(true));
        assert!(parse_life_spec(6, &payload).is_err());
    }

    #[test]
    fn rejects_mismatched_tag_value() {
        let mut payload = sample_payload(r##"{"delta": 1, "op": "life", "player": {"kind": "occurrence_controller_information", "schema_version": 1}}"##);
        payload.as_object_mut().unwrap().insert("op".to_string(), json!("__wrong_tag__"));
        assert!(parse_life_spec(6, &payload).is_err());
    }

    #[test]
    fn rejects_non_object_and_ignores_unknown_dispatch_key() {
        assert!(parse_life_spec(6, &json!([1, 2, 3])).is_err());
        assert_eq!(dispatch_w8_bulk_2_9_06(6, "__unknown_key__", &json!({})).unwrap(), None);
    }

    #[test]
    fn parses_and_dispatches_families_01_to_09() {
        let p = sample_payload(r##"{"delta": 1, "op": "life", "player": {"kind": "occurrence_controller_information", "schema_version": 1}}"##);
        let spec = parse_life_spec(6, &p).expect("life");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "life", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::Life(spec));
        let p = sample_payload(r##"{"count": 1, "op": "draw", "player": "$controller", "private": true}"##);
        let spec = parse_draw_spec(6, &p).expect("draw");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "draw", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::Draw(spec));
        let p = sample_payload(r##"{"event": "continuous", "fragment": {"kind": "query_characteristic_modifier", "value": {"add_abilities": [], "calculation": "per_matching_object", "minimum_count": 0, "power": -1, "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "mana_colors": [], "multiplier": 1, "offset": 0, "query": null, "reduction": "object_count", "schema_version": 4, "scope": "controller_life_total"}, "schema_version": 1, "toughness": -1}}, "handler_id": "ability.static.query-characteristic-modifier.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_query_characteristic_modifier_v1_spec(6, &p).expect("ability.static.query-characteristic-modifier.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "ability.static.query-characteristic-modifier.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::AbilityStaticQueryCharacteristicModifierV1(spec));
        let p = sample_payload(r##"{"op": "retarget_stack_item", "optional": false, "recipient": "$source.zone_object", "source_directed_redirect_version": 1, "stack": "$target.0"}"##);
        let spec = parse_retarget_stack_item_spec(6, &p).expect("retarget_stack_item");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "retarget_stack_item", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::RetargetStackItem(spec));
        let p = sample_payload(r##"{"condition": "hand_size_at_least", "event": "characteristics.evaluate", "handler_id": "activation.price.zero-cycling-alt-cost.v1", "schema_version": 1, "threshold": 7}"##);
        let spec = parse_activation_price_zero_cycling_alt_cost_v1_spec(6, &p).expect("activation.price.zero-cycling-alt-cost.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "activation.price.zero-cycling-alt-cost.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::ActivationPriceZeroCyclingAltCostV1(spec));
        let p = sample_payload(r##"{"body": {"condition": {"exclude_source": false, "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "target_controller": "source_controller"}, "event": "characteristics.evaluate", "handler_id": "continuous.anthem.fixed-query.v2", "modifier": {"power": 2, "toughness": 2}, "schema_version": 2}, "designation": "creature_type", "event": "characteristics.evaluate", "handler_id": "continuous.characteristics.chosen-designation.v1", "schema_version": 1}"##);
        let spec = parse_continuous_characteristics_chosen_designation_v1_spec(6, &p).expect("continuous.characteristics.chosen-designation.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "continuous.characteristics.chosen-designation.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::ContinuousCharacteristicsChosenDesignationV1(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "choices": [{"another": true, "card_type": null, "count": 1, "kind": "tap", "predicate": {"colors_all": [], "colors_any": [], "controller": "$actor", "exclude_ref": "$source", "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": true, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": false, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "zone": "battlefield"}], "cost_text": "{T}, Tap an untapped creature you control", "effect_text": "Add one mana of any color.", "life_payment": 0, "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 1}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 1, "W": 0}}, {"bundle": {"B": 1, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 1, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 1, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{T}, Tap an untapped creature you control: Add one mana of any color.", "sacrifice_source": false, "tap_source": true}, "event": "activate", "handler_id": "ability.activated.mana.selected-cost.v3", "schema_version": 3}"##);
        let spec = parse_ability_activated_mana_selected_cost_v3_spec(6, &p).expect("ability.activated.mana.selected-cost.v3");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "ability.activated.mana.selected-cost.v3", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::AbilityActivatedManaSelectedCostV3(spec));
        let p = sample_payload(r##"{"condition": {"scopes": [{"damage_kind": "any", "scope": {"excluded_source_ref": null, "excluded_target_ref": null, "source_characteristics_all": ["creature", "enchanted"], "source_characteristics_any": [], "source_characteristics_none": [], "source_colors_any": [], "source_colors_none": [], "source_controller_relation": "any", "source_ref": null, "target_characteristics_all": [], "target_characteristics_any": [], "target_characteristics_none": [], "target_controller_relation": "any", "target_kinds": [], "target_ref": "$source"}, "source_controller_turn_only": false}]}, "event": "damage", "handler_id": "prevention.damage.all.v1", "modification": {"amount": "all"}, "schema_version": 1}"##);
        let spec = parse_prevention_damage_all_v1_spec(6, &p).expect("prevention.damage.all.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "prevention.damage.all.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::PreventionDamageAllV1(spec));
        let p = sample_payload(r##"{"event": "cast.cost.modify", "handler_id": "modification.cast-cost.self-public.v1", "reduction": {"schema_version": 1, "terms": [{"metric": {"color": null, "counter_name": null, "kind": "fixed_public_state_condition", "maximum": null, "minimum": null, "public_state": {"amount": 1, "counter_name": null, "kind": "query_count_at_least", "predicate": null, "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "mana_colors": [], "multiplier": 1, "offset": 0, "query": null, "reduction": "object_count", "schema_version": 4, "scope": "players_at_or_below_half_starting_life"}, "schema_version": 2}, "queries": [], "require_all": false, "schema_version": 5, "turn_fact": null}, "reduction": {"GENERIC": 2}, "schema_version": 1}]}, "schema_version": 1}"##);
        let spec = parse_modification_cast_cost_self_public_v1_spec(6, &p).expect("modification.cast-cost.self-public.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "modification.cast-cost.self-public.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::ModificationCastCostSelfPublicV1(spec));
    }

    #[test]
    fn parses_and_dispatches_families_10_to_18() {
        let p = sample_payload(r##"{"event": "continuous", "fragment": {"kind": "ward", "value": {"discard_cards": 1, "generic_cost": 2, "schema_version": 13}}, "handler_id": "ability.trigger.ward.v1", "schema_version": 1}"##);
        let spec = parse_ability_trigger_ward_v1_spec(6, &p).expect("ability.trigger.ward.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "ability.trigger.ward.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::AbilityTriggerWardV1(spec));
        let p = sample_payload(r##"{"event": "continuous", "fragment": {"kind": "ward", "value": {"blight_amount": 2, "schema_version": 4}}, "handler_id": "ability.trigger.ward.fixed-blight.v1", "schema_version": 1}"##);
        let spec = parse_ability_trigger_ward_fixed_blight_v1_spec(6, &p).expect("ability.trigger.ward.fixed-blight.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "ability.trigger.ward.fixed-blight.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::AbilityTriggerWardFixedBlightV1(spec));
        let p = sample_payload(r##"{"event": "damage", "handler_id": "prevention.damage.fixed-self-counter.v1", "require_counter": false, "schema_version": 1}"##);
        let spec = parse_prevention_damage_fixed_self_counter_v1_spec(6, &p).expect("prevention.damage.fixed-self-counter.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "prevention.damage.fixed-self-counter.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::PreventionDamageFixedSelfCounterV1(spec));
        let p = sample_payload(r##"{"cost_text": "{1}{U}", "event": "characteristics.evaluate", "handler_id": "continuous.ability.hand-zone-cycling-grant.v1", "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["hand"]}, "schema_version": 1}"##);
        let spec = parse_continuous_ability_hand_zone_cycling_grant_v1_spec(6, &p).expect("continuous.ability.hand-zone-cycling-grant.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "continuous.ability.hand-zone-cycling-grant.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::ContinuousAbilityHandZoneCyclingGrantV1(spec));
        let p = sample_payload(r##"{"op": "ascend", "player": "$controller"}"##);
        let spec = parse_ascend_spec(6, &p).expect("ascend");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "ascend", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::Ascend(spec));
        let p = sample_payload(r##"{"event": "cast.cost", "grant": {"allow_land_play": true, "origins": ["graveyard"], "predicates_any": [{"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": ["artifact", "battle", "creature", "enchantment", "planeswalker"], "zones": []}], "schema_version": 5, "source_scope": "per_permanent_type_on_own_turn", "without_mana_cost": false}, "handler_id": "permission.action.source-graveyard-permanent-types.v1", "requires_complete_card_program": true, "schema_version": 1}"##);
        let spec = parse_permission_action_source_graveyard_permanent_types_v1_spec(6, &p).expect("permission.action.source-graveyard-permanent-types.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "permission.action.source-graveyard-permanent-types.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::PermissionActionSourceGraveyardPermanentTypesV1(spec));
        let p = sample_payload(r##"{"event": "cast.cost", "grant": {"mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "origin": "any", "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": []}, "schema_version": 2, "turn_limited_scope": "time_counter_limit", "without_mana_cost": true}, "handler_id": "casting.alternative-cost.fixed-battlefield-grant.v1", "requires_complete_card_program": true, "schema_version": 1}"##);
        let spec = parse_casting_alternative_cost_fixed_battlefield_grant_v1_spec(6, &p).expect("casting.alternative-cost.fixed-battlefield-grant.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "casting.alternative-cost.fixed-battlefield-grant.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::CastingAlternativeCostFixedBattlefieldGrantV1(spec));
        let p = sample_payload(r##"{"op": "populate", "schema_version": 3}"##);
        let spec = parse_populate_spec(6, &p).expect("populate");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "populate", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::Populate(spec));
        let p = sample_payload(r##"{"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.conditional-creature-type-removal.v1", "schema_version": 1, "source_condition": {"amount": 6, "counter_name": null, "kind": "query_count_at_most", "predicate": null, "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "mana_colors": ["B", "R"], "multiplier": 1, "offset": 0, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["battlefield"]}, "reduction": "devotion", "schema_version": 2, "scope": "controller_zone"}, "schema_version": 2}}"##);
        let spec = parse_continuous_characteristics_conditional_creature_type_removal_v1_spec(6, &p).expect("continuous.characteristics.conditional-creature-type-removal.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "continuous.characteristics.conditional-creature-type-removal.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::ContinuousCharacteristicsConditionalCreatureTypeRemovalV1(spec));
    }

    #[test]
    fn parses_and_dispatches_families_19_to_27() {
        let p = sample_payload(r##"{"event": "cast.cost", "handler_id": "casting.cost.offering.v1", "offering": {"schema_version": 1, "subtype": "fox"}, "requires_complete_card_program": true, "schema_version": 1}"##);
        let spec = parse_casting_cost_offering_v1_spec(6, &p).expect("casting.cost.offering.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "casting.cost.offering.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::CastingCostOfferingV1(spec));
        let p = sample_payload(r##"{"designation": "jeskai_temur_faction", "event": "zone.change", "handler_id": "replacement.zone.entry-designation.v1", "schema_version": 1}"##);
        let spec = parse_replacement_zone_entry_designation_v1_spec(6, &p).expect("replacement.zone.entry-designation.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "replacement.zone.entry-designation.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::ReplacementZoneEntryDesignationV1(spec));
        let p = sample_payload(r##"{"event": "action.permission", "handler_id": "permission.action.self-loyalty-instant.v1", "permission": "activate_source_loyalty_at_instant", "schema_version": 1}"##);
        let spec = parse_permission_action_self_loyalty_instant_v1_spec(6, &p).expect("permission.action.self-loyalty-instant.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "permission.action.self-loyalty-instant.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::PermissionActionSelfLoyaltyInstantV1(spec));
        let p = sample_payload(r##"{"binding_id": "ability-exile:943be8078e2f094744f470ef", "event": "characteristics.evaluate", "handler_id": "continuous.ability.linked-exile-activated.v1", "schema_version": 1}"##);
        let spec = parse_continuous_ability_linked_exile_activated_v1_spec(6, &p).expect("continuous.ability.linked-exile-activated.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "continuous.ability.linked-exile-activated.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::ContinuousAbilityLinkedExileActivatedV1(spec));
        let p = sample_payload(r##"{"event": "characteristics.evaluate", "fragment": {"kind": "declaration_restriction", "value": {"applies_when_condition": true, "condition": null, "count": 0, "declarations": ["attack", "block"], "includes_planeswalkers": false, "matching": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "mode": "prohibit", "opposing": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "option_relation": null, "scope": "attached", "subject": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "template_id": "attached-attack-block-prohibition-v1"}}, "handler_id": "ability.static.declaration-restriction-component.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_declaration_restriction_component_v1_spec(6, &p).expect("ability.static.declaration-restriction-component.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "ability.static.declaration-restriction-component.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::AbilityStaticDeclarationRestrictionComponentV1(spec));
        let p = sample_payload(r##"{"amount": 3, "color": "R", "op": "mana", "player": "$controller", "source": "$source"}"##);
        let spec = parse_mana_spec(6, &p).expect("mana");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "mana", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::Mana(spec));
        let p = sample_payload(r##"{"binding_id": "ability-exile:bd13f5780bad9347f79dcf69", "event": "characteristics.evaluate", "handler_id": "continuous.characteristics.linked-exile-creature.v1", "schema_version": 1}"##);
        let spec = parse_continuous_characteristics_linked_exile_creature_v1_spec(6, &p).expect("continuous.characteristics.linked-exile-creature.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "continuous.characteristics.linked-exile-creature.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::ContinuousCharacteristicsLinkedExileCreatureV1(spec));
        let p = sample_payload(r##"{"condition": {"affected_player_relation": "source_controller", "draw_ordinal": 1, "turn_relation": "any"}, "event": "draw.reveal_as_drawn", "handler_id": "action.draw.reveal-first.v1", "reveal": {"optional": false, "public": true}, "schema_version": 1}"##);
        let spec = parse_action_draw_reveal_first_v1_spec(6, &p).expect("action.draw.reveal-first.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "action.draw.reveal-first.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::ActionDrawRevealFirstV1(spec));
        let p = sample_payload(r##"{"card": "$target.0", "destination": "library", "op": "move", "position": "top"}"##);
        let spec = parse_move_val_spec(6, &p).expect("move");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "move", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::Move(spec));
    }

    #[test]
    fn parses_and_dispatches_families_28_to_36() {
        let p = sample_payload(r##"{"condition": {"relation": "source_pair", "types_all": ["creature"]}, "event": "characteristics.evaluate", "handler_id": "continuous.soulbond.paired-grant.v1", "modifier": {"add_abilities": [], "add_ability_fragments": [{"kind": "granted_activated", "value": {"ability_id": "ability:granted:front:n2", "cost_text": "{1}{U}", "effect_text": "Exile this creature, then return it to the battlefield under your control.", "fixed_mana_outputs": [], "mana": {"GENERIC": 1, "U": 1}, "mana_ability": false, "schema_version": 1, "semantic_key": "ebef6d84-b724-4a84-bcde-8eb6dc06717d:ability:granted:front:n2", "sorcery_speed": false, "tap_source": false}}], "add_rules_text": [], "base_power": null, "base_toughness": null, "color_operations": [], "power": 0, "quantity": null, "quantity_power": 0, "quantity_toughness": 0, "remove_abilities": [], "remove_all_abilities": false, "toughness": 0, "type_operations": []}, "schema_version": 1}"##);
        let spec = parse_continuous_soulbond_paired_grant_v1_spec(6, &p).expect("continuous.soulbond.paired-grant.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "continuous.soulbond.paired-grant.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::ContinuousSoulbondPairedGrantV1(spec));
        let p = sample_payload(r##"{"counter": "+1/+1", "exclude_source": true, "op": "counter_all_subtype", "per_object_characteristic": "toughness", "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "query_counter_placement": 2, "relation": "controller", "source": "$source"}"##);
        let spec = parse_counter_all_subtype_spec(6, &p).expect("counter_all_subtype");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "counter_all_subtype", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::CounterAllSubtype(spec));
        let p = sample_payload(r##"{"event": "spell.cast.keyword.grant", "grant": {"instances": 2, "minimum_mana_value": 7, "origin": "hand", "predicate": {"colorless": true, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "state_predicate": null, "subtypes_all": [], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": []}}, "handler_id": "rule.spell.cascade.battlefield-grant.v1", "requires_complete_card_program": true, "schema_version": 1}"##);
        let spec = parse_rule_spell_cascade_battlefield_grant_v1_spec(6, &p).expect("rule.spell.cascade.battlefield-grant.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "rule.spell.cascade.battlefield-grant.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::RuleSpellCascadeBattlefieldGrantV1(spec));
        let p = sample_payload(r##"{"binding_id": "ability-exile:89643867a54a01d4c42db80d", "event": "characteristics.evaluate", "handler_id": "continuous.characteristics.linked-exile-modifier.v1", "schema_version": 1, "scope": "self_creature_stats"}"##);
        let spec = parse_continuous_characteristics_linked_exile_modifier_v1_spec(6, &p).expect("continuous.characteristics.linked-exile-modifier.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "continuous.characteristics.linked-exile-modifier.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::ContinuousCharacteristicsLinkedExileModifierV1(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab3", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": null, "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{T}, Remove X storage counters from this land", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": "storage_split:WUBRG", "effect_text": "Add X mana in any combination of colors. Spend this mana only to cast Dragon spells or activate abilities of Dragons.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 2, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": true, "mana_spend_restriction": "mana-restriction-v1|ability.subtypes_any=dragon|spell.subtypes_any=dragon", "oracle_line": "{T}, Remove X storage counters from this land: Add X mana in any combination of colors. Spend this mana only to cast Dragon spells or activate abilities of Dragons.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "source_counter_removal_cost": {"amount": 0, "counter_name": "storage", "schema_version": 3}, "tap_source": true, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "ability.activated.mana.storage-split.v1", "schema_version": 1}"##);
        let spec = parse_ability_activated_mana_storage_split_v1_spec(6, &p).expect("ability.activated.mana.storage-split.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "ability.activated.mana.storage-split.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::AbilityActivatedManaStorageSplitV1(spec));
        let p = sample_payload(r##"{"event": "continuous", "fragment": {"kind": "ward", "value": {"discard_cards": 1, "discard_random": true, "schema_version": 9}}, "handler_id": "ability.trigger.ward.fixed-nonmana.v1", "schema_version": 1}"##);
        let spec = parse_ability_trigger_ward_fixed_nonmana_v1_spec(6, &p).expect("ability.trigger.ward.fixed-nonmana.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "ability.trigger.ward.fixed-nonmana.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::AbilityTriggerWardFixedNonmanaV1(spec));
        let p = sample_payload(r##"{"event": "cast.permission", "handler_id": "permission.cast.classic-flash-cleanup.v1", "permission": {"schema_version": 1, "scope": "this_face", "timing": "instant"}, "schema_version": 1}"##);
        let spec = parse_permission_cast_classic_flash_cleanup_v1_spec(6, &p).expect("permission.cast.classic-flash-cleanup.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "permission.cast.classic-flash-cleanup.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::PermissionCastClassicFlashCleanupV1(spec));
        let p = sample_payload(r##"{"event": "action.permission", "handler_id": "permission.action.controlled-planeswalker-loyalty-twice.v1", "permission": "activate_controlled_loyalty_twice", "schema_version": 1}"##);
        let spec = parse_permission_action_controlled_planeswalker_loyalty_twice_v1_spec(6, &p).expect("permission.action.controlled-planeswalker-loyalty-twice.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "permission.action.controlled-planeswalker-loyalty-twice.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::PermissionActionControlledPlaneswalkerLoyaltyTwiceV1(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "cost_text": "Discard your hand, Sacrifice this artifact", "effect_text": "Add three mana of any one color. Activate only as an instant.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 3}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 3, "W": 0}}, {"bundle": {"B": 3, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 0, "R": 3, "U": 0, "W": 0}}, {"bundle": {"B": 0, "C": 0, "G": 3, "R": 0, "U": 0, "W": 0}}], "oracle_line": "Discard your hand, Sacrifice this artifact: Add three mana of any one color. Activate only as an instant.", "result": {"amount": 0, "kind": "whole_hand_mana_cost", "schema_version": 6}, "sacrifice_source": true, "tap_source": false}, "event": "activate", "handler_id": "ability.activated.mana.whole-hand-sacrifice.v9", "schema_version": 9}"##);
        let spec = parse_ability_activated_mana_whole_hand_sacrifice_v9_spec(6, &p).expect("ability.activated.mana.whole-hand-sacrifice.v9");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "ability.activated.mana.whole-hand-sacrifice.v9", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::AbilityActivatedManaWholeHandSacrificeV9(spec));
    }

    #[test]
    fn parses_and_dispatches_families_37_to_45() {
        let p = sample_payload(r##"{"event": "action.permission", "handler_id": "permission.action.mana-white-as-red.v1", "permission": "mana_white_as_red", "schema_version": 1}"##);
        let spec = parse_permission_action_mana_white_as_red_v1_spec(6, &p).expect("permission.action.mana-white-as-red.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "permission.action.mana-white-as-red.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::PermissionActionManaWhiteAsRedV1(spec));
        let p = sample_payload(r##"{"event": "cast.cost", "flashback": {"ability_id": "ab2", "cost_text": "{8}{W}{W}", "life_payment": null, "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 8, "R": 0, "U": 0, "W": 2}, "oracle_line": "Flashback {8}{W}{W}. This spell costs {X} less to cast this way, where X is the greatest mana value of a commander you own on the battlefield or in the command zone. (You may cast this card from your graveyard for its flashback cost. Then exile it.)", "owned_commander_reduction": true, "schema_version": 1}, "handler_id": "casting.flashback.owned-commander-reduction.v1", "requires_complete_card_program": true, "schema_version": 1}"##);
        let spec = parse_casting_flashback_owned_commander_reduction_v1_spec(6, &p).expect("casting.flashback.owned-commander-reduction.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "casting.flashback.owned-commander-reduction.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::CastingFlashbackOwnedCommanderReductionV1(spec));
        let p = sample_payload(r##"{"op": "search_opp_lib_onto_bf", "search_opp_lib_onto_bf": {"card_type": "artifact", "controller": "$controller"}, "search_opp_lib_onto_bf_version": 1}"##);
        let spec = parse_search_opp_lib_onto_bf_spec(6, &p).expect("search_opp_lib_onto_bf");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "search_opp_lib_onto_bf", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::SearchOppLibOntoBf(spec));
        let p = sample_payload(r##"{"condition": {"combat": null, "source_controller_relation": "any", "source_types_all": [], "target_controller_relation": "source_controller", "target_kinds": ["player"], "target_types_all": []}, "event": "damage", "handler_id": "replacement.damage.redirect-to-equipped-creature.v1", "modification": {"destination": "equipped_creature"}, "schema_version": 1}"##);
        let spec = parse_replacement_damage_redirect_to_equipped_creature_v1_spec(6, &p).expect("replacement.damage.redirect-to-equipped-creature.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "replacement.damage.redirect-to-equipped-creature.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::ReplacementDamageRedirectToEquippedCreatureV1(spec));
        let p = sample_payload(r##"{"event": "characteristics.evaluate", "handler_id": "continuous.ability.owned-off-battlefield-flash.v1", "schema_version": 1}"##);
        let spec = parse_continuous_ability_owned_off_battlefield_flash_v1_spec(6, &p).expect("continuous.ability.owned-off-battlefield-flash.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "continuous.ability.owned-off-battlefield-flash.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::ContinuousAbilityOwnedOffBattlefieldFlashV1(spec));
        let p = sample_payload(r##"{"event": "cast.cost", "fingerprint": "f3c75f2496682c5d7587e9659608cd294386b616b6e74cd5b61afbaa7e2fdcd2", "handler_id": "beam-me-up-fixed-mana-v1", "schema_version": 1, "spec": {"colored": [["W", 1]], "cost_text": "{2}{W}", "generic": 2, "schema_version": 1}}"##);
        let spec = parse_beam_me_up_fixed_mana_v1_spec(6, &p).expect("beam-me-up-fixed-mana-v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "beam-me-up-fixed-mana-v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::BeamMeUpFixedManaV1(spec));
        let p = sample_payload(r##"{"event": "cast.cost", "grant": {"cast_rider": "graveyard_exile", "origins": ["graveyard"], "predicates_any": [{"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["instant"], "types_any": [], "zones": []}, {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["sorcery"], "types_any": [], "zones": []}], "schema_version": 2, "without_mana_cost": false}, "handler_id": "permission.cast.source-once-own-turn.graveyard-exile.v1", "requires_complete_card_program": true, "schema_version": 1}"##);
        let spec = parse_permission_cast_source_once_own_turn_graveyard_exile_v1_spec(6, &p).expect("permission.cast.source-once-own-turn.graveyard-exile.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "permission.cast.source-once-own-turn.graveyard-exile.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::PermissionCastSourceOnceOwnTurnGraveyardExileV1(spec));
        let p = sample_payload(r##"{"event": "cast.cost", "handler_id": "casting.kicker.fixed-mana.v1", "kicker": {"ability_id": "ab1", "cost_text": "{X}", "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "oracle_line": "Kicker {X}. X can't be 0. (You may pay an additional {X} as you cast this spell.)", "schema_version": 2}, "requires_complete_card_program": true, "schema_version": 1}"##);
        let spec = parse_casting_kicker_fixed_mana_v1_spec(6, &p).expect("casting.kicker.fixed-mana.v1");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "casting.kicker.fixed-mana.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::CastingKickerFixedManaV1(spec));
        let p = sample_payload(r##"{"card": "$target.0", "exile_on_graveyard": true, "op": "exile_opponents_graveyards_for_turn_cast", "player": "$controller", "schema_version": 2}"##);
        let spec = parse_exile_opponents_graveyards_for_turn_cast_spec(6, &p).expect("exile_opponents_graveyards_for_turn_cast");
        let dispatched = dispatch_w8_bulk_2_9_06(6, "exile_opponents_graveyards_for_turn_cast", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2906Spec::ExileOpponentsGraveyardsForTurnCast(spec));
    }

}
