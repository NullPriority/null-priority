//! W8_HOOKLIST:
//! Additive Wave 8X zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 24)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (non-`p2_`,
//! non-`card_level_only`) whose `oracle_id` begins with hex `2` or `3`,
//! sorted by `oracle_id` ascending, slice `[135:180]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8x_06_bulk_2_9_24.json`).
//!
//! Covered families (45 total):
//!  1. `continuous.characteristics.graveyard-public-state.v1` (232284f7-c623-4895-9ab9-8b1a39926830) -> `ContinuousCharacteristicsGraveyardPublicStateV1Spec`
//!  2. `activation.catalog.pinned.v1` (23270e4a-a222-4ffb-a946-d0e20d665187) -> `ActivationCatalogPinnedV1Spec`
//!  3. `ability.static.landwalk-block-permission.v1` (232d7613-4156-4bf5-9746-97fc79e4193d) -> `AbilityStaticLandwalkBlockPermissionV1Spec`
//!  4. `exile_public_graveyard_targets` (23320d55-80cb-4da3-a53c-8c75abdc8c8f) -> `ExilePublicGraveyardTargetsSpec`
//!  5. `replacement.zone.tribute-entry.v1` (2341b59b-ce46-4efe-be94-c3851d3cd9e8) -> `ReplacementZoneTributeEntryV1Spec`
//!  6. `ability.static.query-power-toughness-definition.v1` (23425b11-e40d-4f68-8903-3084ad45319f) -> `AbilityStaticQueryPowerToughnessDefinitionV1Spec`
//!  7. `cumulative_upkeep` (2346be19-7344-4f11-be2c-a22750cb7e1d) -> `CumulativeUpkeepSpec`
//!  8. `draw` (234f1c4b-dd0c-4c4e-b3c1-3b9ccfc42226) -> `DrawSpec`
//!  9. `activation.catalog.pinned.v1__234ff22f` (234ff22f-2ff1-4a73-a7c5-e9c53557c4c6) -> `ActivationCatalogPinnedV1234ff22fSpec`
//! 10. `draw__235e3231` (235e3231-c5e5-4696-a867-705b2c4158fe) -> `Draw235e3231Spec`
//! 11. `continuous.anthem.fixed-query.v2` (2361ca87-6352-4ba3-8d91-b3d71242914d) -> `ContinuousAnthemFixedQueryV2Spec`
//! 12. `modify_stats_until_end_of_turn` (23643af9-00b7-45e1-8471-7031d08bbe30) -> `ModifyStatsUntilEndOfTurnSpec`
//! 13. `create_token` (23674648-d1a0-437d-8a0b-4173c75b4507) -> `CreateTokenSpec`
//! 14. `rule.cascade.land-tapped.v1` (23695bc2-86d3-4d78-b374-9e83c4cc9cc4) -> `RuleCascadeLandTappedV1Spec`
//! 15. `prevention.damage.static-source-incarnation-counter.v1` (236e1f57-7ef5-455a-82a6-8ff6b85d8849) -> `PreventionDamageStaticSourceIncarnationCounterV1Spec`
//! 16. `casting.megamorph.fixed-mana.v1` (2373e035-25f7-473a-9386-2093f77d3f94) -> `CastingMegamorphFixedManaV1Spec`
//! 17. `p2_b5_05_cantankerous_captain` (2375e6e4-bea2-4fa2-b0d5-467e3076962c) -> `P2B505CantankerousCaptainSpec`
//! 18. `activation.catalog.pinned.v1__237758f3` (237758f3-84b2-4e5b-a2c7-b28c893e2790) -> `ActivationCatalogPinnedV1237758f3Spec`
//! 19. `activation.catalog.pinned.v1__2378d6fc` (2378d6fc-b6ba-4a44-b951-5698ed507e4c) -> `ActivationCatalogPinnedV12378d6fcSpec`
//! 20. `ability.static.enchant.v1` (237b87f4-783b-40ac-9fcf-4ae76a33229d) -> `AbilityStaticEnchantV1Spec`
//! 21. `ability.activated.self-zone-move.v1` (23820b45-2f3a-4b6e-99ea-d84caccb7e37) -> `AbilityActivatedSelfZoneMoveV1Spec`
//! 22. `casting.additional.paid-entry-copy.v1` (23878990-dcbd-4a2a-b4f7-ee7edb396c71) -> `CastingAdditionalPaidEntryCopyV1Spec`
//! 23. `counter_stack_target` (23917517-7561-45b3-b156-77cd2f340466) -> `CounterStackTargetSpec`
//! 24. `move_if_in_zone` (2392a41a-59d3-4749-be94-4d9df0af9c4c) -> `MoveIfInZoneSpec`
//! 25. `activation.catalog.pinned.v1__2396299a` (2396299a-c031-4020-b13e-1f9bf9d64511) -> `ActivationCatalogPinnedV12396299aSpec`
//! 26. `ability.activated.mana.selected-cost.v3` (239fea8d-c49d-40bc-96e1-b84d328a0e1e) -> `AbilityActivatedManaSelectedCostV3Spec`
//! 27. `ability.static.trigger-participation.v2` (23a79523-4be0-4d17-80aa-5ea024cb3463) -> `AbilityStaticTriggerParticipationV2Spec`
//! 28. `time_travel` (23af0a0a-1d12-47c7-b191-2bd3f84eea93) -> `TimeTravelSpec`
//! 29. `choose_cards_apnap` (23b7fd18-3129-448f-881f-947ba988f98d) -> `ChooseCardsApnapSpec`
//! 30. `continuous.characteristics.fixed-query-grant.v1` (23bd166b-d766-4d03-8016-6708481d2195) -> `ContinuousCharacteristicsFixedQueryGrantV1Spec`
//! 31. `place_counters_on_targets` (23c75386-8011-4ee4-97e2-eaafeb20b788) -> `PlaceCountersOnTargetsSpec`
//! 32. `activation.catalog.pinned.v1__23c881f8` (23c881f8-37c7-4899-890e-9f6e26f9f560) -> `ActivationCatalogPinnedV123c881f8Spec`
//! 33. `recycle_graveyards_into_libraries` (23d3e5fe-3f82-44cf-91a1-6646a12a0255) -> `RecycleGraveyardsIntoLibrariesSpec`
//! 34. `apply_source_characteristics_until_end_of_turn` (23d5d43c-ec78-42dd-a53e-a1ee91c94b1d) -> `ApplySourceCharacteristicsUntilEndOfTurnSpec`
//! 35. `activation.catalog.pinned.v1__23ea480c` (23ea480c-99e3-4cbf-8d24-9ea92230f57b) -> `ActivationCatalogPinnedV123ea480cSpec`
//! 36. `set_life_total` (23ecb4bb-b295-46f5-9fd8-a4c66ce80c23) -> `SetLifeTotalSpec`
//! 37. `prevention.damage.noncombat_life_gain.v1` (23ef92b0-2298-4e8d-bf64-46d096c84a9d) -> `PreventionDamageNoncombatLifeGainV1Spec`
//! 38. `damage` (23f86ee2-b1e3-45c2-bfd5-044919033922) -> `DamageSpec`
//! 39. `ability.activated.mana.fixed-output.v1` (23f93411-f83c-4ed2-abed-99cf905f7d7f) -> `AbilityActivatedManaFixedOutputV1Spec`
//! 40. `activation.catalog.pinned.v1__23f9bee4` (23f9bee4-ac7e-4828-82c0-576fee0d29b7) -> `ActivationCatalogPinnedV123f9bee4Spec`
//! 41. `investigate_sequential` (24038629-7c12-45ef-8ec4-0d2bb3e2265c) -> `InvestigateSequentialSpec`
//! 42. `activation.catalog.pinned.v1__240f0835` (240f0835-36af-4ad8-9336-d6d3d816d293) -> `ActivationCatalogPinnedV1240f0835Spec`
//! 43. `mill` (241117a0-8305-48bb-9cb9-9b01e86e08f7) -> `MillSpec`
//! 44. `continuous.ability.fixed-query-keyword-grant.v1` (242dfae4-504c-45d4-9a49-f7ab515fd23a) -> `ContinuousAbilityFixedQueryKeywordGrantV1Spec`
//! 45. `p2_b5_58_sahagin_trigger` (24310f49-2156-4c0d-b3b1-40ca3182474f) -> `P2B558SahaginTriggerSpec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero stub macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating on
//! every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_2_9_24;` alongside sibling `w8_*` modules.
//! 2. In opcode/handler dispatch when `ctx.schema_version >= 6`:
//!      - "continuous.characteristics.graveyard-public-state.v1" => super::w8_bulk_2_9_24::parse_continuous_characteristics_graveyard_public_state_v1_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1" => super::w8_bulk_2_9_24::parse_activation_catalog_pinned_v1_spec(ctx.schema_version, node)
//!      - "ability.static.landwalk-block-permission.v1" => super::w8_bulk_2_9_24::parse_ability_static_landwalk_block_permission_v1_spec(ctx.schema_version, node)
//!      - "exile_public_graveyard_targets" => super::w8_bulk_2_9_24::parse_exile_public_graveyard_targets_spec(ctx.schema_version, node)
//!      - "replacement.zone.tribute-entry.v1" => super::w8_bulk_2_9_24::parse_replacement_zone_tribute_entry_v1_spec(ctx.schema_version, node)
//!      - "ability.static.query-power-toughness-definition.v1" => super::w8_bulk_2_9_24::parse_ability_static_query_power_toughness_definition_v1_spec(ctx.schema_version, node)
//!      - "cumulative_upkeep" => super::w8_bulk_2_9_24::parse_cumulative_upkeep_spec(ctx.schema_version, node)
//!      - "draw" => super::w8_bulk_2_9_24::parse_draw_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__234ff22f" => super::w8_bulk_2_9_24::parse_activation_catalog_pinned_v1_234ff22f_spec(ctx.schema_version, node)
//!      - "draw__235e3231" => super::w8_bulk_2_9_24::parse_draw_235e3231_spec(ctx.schema_version, node)
//!      - "continuous.anthem.fixed-query.v2" => super::w8_bulk_2_9_24::parse_continuous_anthem_fixed_query_v2_spec(ctx.schema_version, node)
//!      - "modify_stats_until_end_of_turn" => super::w8_bulk_2_9_24::parse_modify_stats_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "create_token" => super::w8_bulk_2_9_24::parse_create_token_spec(ctx.schema_version, node)
//!      - "rule.cascade.land-tapped.v1" => super::w8_bulk_2_9_24::parse_rule_cascade_land_tapped_v1_spec(ctx.schema_version, node)
//!      - "prevention.damage.static-source-incarnation-counter.v1" => super::w8_bulk_2_9_24::parse_prevention_damage_static_source_incarnation_counter_v1_spec(ctx.schema_version, node)
//!      - "casting.megamorph.fixed-mana.v1" => super::w8_bulk_2_9_24::parse_casting_megamorph_fixed_mana_v1_spec(ctx.schema_version, node)
//!      - "p2_b5_05_cantankerous_captain" => super::w8_bulk_2_9_24::parse_p2_b5_05_cantankerous_captain_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__237758f3" => super::w8_bulk_2_9_24::parse_activation_catalog_pinned_v1_237758f3_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__2378d6fc" => super::w8_bulk_2_9_24::parse_activation_catalog_pinned_v1_2378d6fc_spec(ctx.schema_version, node)
//!      - "ability.static.enchant.v1" => super::w8_bulk_2_9_24::parse_ability_static_enchant_v1_spec(ctx.schema_version, node)
//!      - "ability.activated.self-zone-move.v1" => super::w8_bulk_2_9_24::parse_ability_activated_self_zone_move_v1_spec(ctx.schema_version, node)
//!      - "casting.additional.paid-entry-copy.v1" => super::w8_bulk_2_9_24::parse_casting_additional_paid_entry_copy_v1_spec(ctx.schema_version, node)
//!      - "counter_stack_target" => super::w8_bulk_2_9_24::parse_counter_stack_target_spec(ctx.schema_version, node)
//!      - "move_if_in_zone" => super::w8_bulk_2_9_24::parse_move_if_in_zone_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__2396299a" => super::w8_bulk_2_9_24::parse_activation_catalog_pinned_v1_2396299a_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.selected-cost.v3" => super::w8_bulk_2_9_24::parse_ability_activated_mana_selected_cost_v3_spec(ctx.schema_version, node)
//!      - "ability.static.trigger-participation.v2" => super::w8_bulk_2_9_24::parse_ability_static_trigger_participation_v2_spec(ctx.schema_version, node)
//!      - "time_travel" => super::w8_bulk_2_9_24::parse_time_travel_spec(ctx.schema_version, node)
//!      - "choose_cards_apnap" => super::w8_bulk_2_9_24::parse_choose_cards_apnap_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.fixed-query-grant.v1" => super::w8_bulk_2_9_24::parse_continuous_characteristics_fixed_query_grant_v1_spec(ctx.schema_version, node)
//!      - "place_counters_on_targets" => super::w8_bulk_2_9_24::parse_place_counters_on_targets_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__23c881f8" => super::w8_bulk_2_9_24::parse_activation_catalog_pinned_v1_23c881f8_spec(ctx.schema_version, node)
//!      - "recycle_graveyards_into_libraries" => super::w8_bulk_2_9_24::parse_recycle_graveyards_into_libraries_spec(ctx.schema_version, node)
//!      - "apply_source_characteristics_until_end_of_turn" => super::w8_bulk_2_9_24::parse_apply_source_characteristics_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__23ea480c" => super::w8_bulk_2_9_24::parse_activation_catalog_pinned_v1_23ea480c_spec(ctx.schema_version, node)
//!      - "set_life_total" => super::w8_bulk_2_9_24::parse_set_life_total_spec(ctx.schema_version, node)
//!      - "prevention.damage.noncombat_life_gain.v1" => super::w8_bulk_2_9_24::parse_prevention_damage_noncombat_life_gain_v1_spec(ctx.schema_version, node)
//!      - "damage" => super::w8_bulk_2_9_24::parse_damage_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1" => super::w8_bulk_2_9_24::parse_ability_activated_mana_fixed_output_v1_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__23f9bee4" => super::w8_bulk_2_9_24::parse_activation_catalog_pinned_v1_23f9bee4_spec(ctx.schema_version, node)
//!      - "investigate_sequential" => super::w8_bulk_2_9_24::parse_investigate_sequential_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1__240f0835" => super::w8_bulk_2_9_24::parse_activation_catalog_pinned_v1_240f0835_spec(ctx.schema_version, node)
//!      - "mill" => super::w8_bulk_2_9_24::parse_mill_spec(ctx.schema_version, node)
//!      - "continuous.ability.fixed-query-keyword-grant.v1" => super::w8_bulk_2_9_24::parse_continuous_ability_fixed_query_keyword_grant_v1_spec(ctx.schema_version, node)
//!      - "p2_b5_58_sahagin_trigger" => super::w8_bulk_2_9_24::parse_p2_b5_58_sahagin_trigger_spec(ctx.schema_version, node)

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_24_SCHEMA_VERSION: u16 = 6;

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_2_9_24_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_BULK_2_9_24_SCHEMA_VERSION}, got {schema_version}"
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
const CONTINUOUS_CHARACTERISTICS_GRAVEYARD_PUBLIC_STATE_V1_KEYS: &[&str] = &["event", "handler_id", "modifier", "schema_version", "source_condition", "target"];
const ACTIVATION_CATALOG_PINNED_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ABILITY_STATIC_LANDWALK_BLOCK_PERMISSION_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const EXILE_PUBLIC_GRAVEYARD_TARGETS_KEYS: &[&str] = &["cards", "followup", "maximum_targets", "op"];
const REPLACEMENT_ZONE_TRIBUTE_ENTRY_V1_KEYS: &[&str] = &["amount", "event", "handler_id", "link_id", "schema_version"];
const ABILITY_STATIC_QUERY_POWER_TOUGHNESS_DEFINITION_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const CUMULATIVE_UPKEEP_KEYS: &[&str] = &["cost_per_counter", "op", "player", "source"];
const DRAW_KEYS: &[&str] = &["count", "op", "player", "private"];
const ACTIVATION_CATALOG_PINNED_V1_234FF22F_KEYS: &[&str] = &["ability", "event", "handler_id", "requires_complete_card_program", "schema_version"];
const DRAW_235E3231_KEYS: &[&str] = &["count", "op", "player", "private"];
const CONTINUOUS_ANTHEM_FIXED_QUERY_V2_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const MODIFY_STATS_UNTIL_END_OF_TURN_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const CREATE_TOKEN_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const RULE_CASCADE_LAND_TAPPED_V1_KEYS: &[&str] = &["event", "handler_id", "requires_complete_card_program", "schema_version"];
const PREVENTION_DAMAGE_STATIC_SOURCE_INCARNATION_COUNTER_V1_KEYS: &[&str] = &["condition", "event", "handler_id", "modification", "schema_version"];
const CASTING_MEGAMORPH_FIXED_MANA_V1_KEYS: &[&str] = &["event", "face_down_method", "handler_id", "requires_complete_card_program", "schema_version"];
const P2_B5_05_CANTANKEROUS_CAPTAIN_KEYS: &[&str] = &["op", "p2_b5_05_version", "player"];
const ACTIVATION_CATALOG_PINNED_V1_237758F3_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ACTIVATION_CATALOG_PINNED_V1_2378D6FC_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ABILITY_STATIC_ENCHANT_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const ABILITY_ACTIVATED_SELF_ZONE_MOVE_V1_KEYS: &[&str] = &["event", "handler_id", "move", "requires_complete_card_program", "schema_version"];
const CASTING_ADDITIONAL_PAID_ENTRY_COPY_V1_KEYS: &[&str] = &["event", "handler_id", "paid_copy", "requires_complete_card_program", "schema_version"];
const COUNTER_STACK_TARGET_KEYS: &[&str] = &["counter_if_shares_color_with_controlled_creature_version", "op", "stack"];
const MOVE_IF_IN_ZONE_KEYS: &[&str] = &["card", "components", "composition", "destination", "event_library_move_version", "expected_zone_change_counter", "from", "op", "owner", "position", "shuffle"];
const ACTIVATION_CATALOG_PINNED_V1_2396299A_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ABILITY_ACTIVATED_MANA_SELECTED_COST_V3_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ABILITY_STATIC_TRIGGER_PARTICIPATION_V2_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const TIME_TRAVEL_KEYS: &[&str] = &["op"];
const CHOOSE_CARDS_APNAP_KEYS: &[&str] = &["actor", "count", "hidden", "op", "players", "predicate", "prompt", "target", "then", "zone"];
const CONTINUOUS_CHARACTERISTICS_FIXED_QUERY_GRANT_V1_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const PLACE_COUNTERS_ON_TARGETS_KEYS: &[&str] = &["amount", "cards", "counter", "maximum_targets", "op", "schema_version", "source"];
const ACTIVATION_CATALOG_PINNED_V1_23C881F8_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const RECYCLE_GRAVEYARDS_INTO_LIBRARIES_KEYS: &[&str] = &["op", "player", "recycling"];
const APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const ACTIVATION_CATALOG_PINNED_V1_23EA480C_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const SET_LIFE_TOTAL_KEYS: &[&str] = &["op", "player", "schema_version", "value"];
const PREVENTION_DAMAGE_NONCOMBAT_LIFE_GAIN_V1_KEYS: &[&str] = &["condition", "event", "handler_id", "modification", "schema_version"];
const DAMAGE_KEYS: &[&str] = &["amount", "op", "source", "target"];
const ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const ACTIVATION_CATALOG_PINNED_V1_23F9BEE4_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const INVESTIGATE_SEQUENTIAL_KEYS: &[&str] = &["controller", "count", "op", "schema_version"];
const ACTIVATION_CATALOG_PINNED_V1_240F0835_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const MILL_KEYS: &[&str] = &["count", "op", "player"];
const CONTINUOUS_ABILITY_FIXED_QUERY_KEYWORD_GRANT_V1_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const P2_B5_58_SAHAGIN_TRIGGER_KEYS: &[&str] = &["op", "p2_b5_58_version", "player"];

// ---------------------------------------------------------------------------
// Typed Spec Structs & Strict Parsers (45 families)
// ---------------------------------------------------------------------------

//  1. `continuous.characteristics.graveyard-public-state.v1` (232284f7-c623-4895-9ab9-8b1a39926830, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsGraveyardPublicStateV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
    pub source_condition: Value,
    pub target: Value,
}

pub fn parse_continuous_characteristics_graveyard_public_state_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousCharacteristicsGraveyardPublicStateV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CONTINUOUS_CHARACTERISTICS_GRAVEYARD_PUBLIC_STATE_V1_KEYS,
        ("handler_id", "continuous.characteristics.graveyard-public-state.v1"),
        "continuous.characteristics.graveyard-public-state.v1",
    )
}

//  2. `activation.catalog.pinned.v1` (23270e4a-a222-4ffb-a946-d0e20d665187, `ability:ab3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1",
    )
}

//  3. `ability.static.landwalk-block-permission.v1` (232d7613-4156-4bf5-9746-97fc79e4193d, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticLandwalkBlockPermissionV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_landwalk_block_permission_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticLandwalkBlockPermissionV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_STATIC_LANDWALK_BLOCK_PERMISSION_V1_KEYS,
        ("handler_id", "ability.static.landwalk-block-permission.v1"),
        "ability.static.landwalk-block-permission.v1",
    )
}

//  4. `exile_public_graveyard_targets` (23320d55-80cb-4da3-a53c-8c75abdc8c8f, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePublicGraveyardTargetsSpec {
    pub cards: String,
    pub followup: Value,
    pub maximum_targets: i64,
    pub op: String,
}

pub fn parse_exile_public_graveyard_targets_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ExilePublicGraveyardTargetsSpec> {
    parse_strict_typed(
        schema_version,
        value,
        EXILE_PUBLIC_GRAVEYARD_TARGETS_KEYS,
        ("op", "exile_public_graveyard_targets"),
        "exile_public_graveyard_targets",
    )
}

//  5. `replacement.zone.tribute-entry.v1` (2341b59b-ce46-4efe-be94-c3851d3cd9e8, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneTributeEntryV1Spec {
    pub amount: i64,
    pub event: String,
    pub handler_id: String,
    pub link_id: String,
    pub schema_version: i64,
}

pub fn parse_replacement_zone_tribute_entry_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReplacementZoneTributeEntryV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        REPLACEMENT_ZONE_TRIBUTE_ENTRY_V1_KEYS,
        ("handler_id", "replacement.zone.tribute-entry.v1"),
        "replacement.zone.tribute-entry.v1",
    )
}

//  6. `ability.static.query-power-toughness-definition.v1` (23425b11-e40d-4f68-8903-3084ad45319f, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticQueryPowerToughnessDefinitionV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_query_power_toughness_definition_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticQueryPowerToughnessDefinitionV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_STATIC_QUERY_POWER_TOUGHNESS_DEFINITION_V1_KEYS,
        ("handler_id", "ability.static.query-power-toughness-definition.v1"),
        "ability.static.query-power-toughness-definition.v1",
    )
}

//  7. `cumulative_upkeep` (2346be19-7344-4f11-be2c-a22750cb7e1d, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CumulativeUpkeepSpec {
    pub cost_per_counter: Value,
    pub op: String,
    pub player: String,
    pub source: String,
}

pub fn parse_cumulative_upkeep_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CumulativeUpkeepSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CUMULATIVE_UPKEEP_KEYS,
        ("op", "cumulative_upkeep"),
        "cumulative_upkeep",
    )
}

//  8. `draw` (234f1c4b-dd0c-4c4e-b3c1-3b9ccfc42226, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawSpec {
    pub count: Value,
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

//  9. `activation.catalog.pinned.v1__234ff22f` (234ff22f-2ff1-4a73-a7c5-e9c53557c4c6, `ability:ab2-reconfigure-attach`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1234ff22fSpec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_234ff22f_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1234ff22fSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_234FF22F_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__234ff22f",
    )
}

// 10. `draw__235e3231` (235e3231-c5e5-4696-a867-705b2c4158fe, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Draw235e3231Spec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

pub fn parse_draw_235e3231_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<Draw235e3231Spec> {
    parse_strict_typed(
        schema_version,
        value,
        DRAW_235E3231_KEYS,
        ("op", "draw"),
        "draw__235e3231",
    )
}

// 11. `continuous.anthem.fixed-query.v2` (2361ca87-6352-4ba3-8d91-b3d71242914d, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAnthemFixedQueryV2Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
}

pub fn parse_continuous_anthem_fixed_query_v2_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousAnthemFixedQueryV2Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CONTINUOUS_ANTHEM_FIXED_QUERY_V2_KEYS,
        ("handler_id", "continuous.anthem.fixed-query.v2"),
        "continuous.anthem.fixed-query.v2",
    )
}

// 12. `modify_stats_until_end_of_turn` (23643af9-00b7-45e1-8471-7031d08bbe30, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub power: Value,
    pub toughness: Value,
}

pub fn parse_modify_stats_until_end_of_turn_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ModifyStatsUntilEndOfTurnSpec> {
    parse_strict_typed(
        schema_version,
        value,
        MODIFY_STATS_UNTIL_END_OF_TURN_KEYS,
        ("op", "modify_stats_until_end_of_turn"),
        "modify_stats_until_end_of_turn",
    )
}

// 13. `create_token` (23674648-d1a0-437d-8a0b-4173c75b4507, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpec {
    pub characteristics: Value,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

pub fn parse_create_token_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CreateTokenSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CREATE_TOKEN_KEYS,
        ("op", "create_token"),
        "create_token",
    )
}

// 14. `rule.cascade.land-tapped.v1` (23695bc2-86d3-4d78-b374-9e83c4cc9cc4, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RuleCascadeLandTappedV1Spec {
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_rule_cascade_land_tapped_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<RuleCascadeLandTappedV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        RULE_CASCADE_LAND_TAPPED_V1_KEYS,
        ("handler_id", "rule.cascade.land-tapped.v1"),
        "rule.cascade.land-tapped.v1",
    )
}

// 15. `prevention.damage.static-source-incarnation-counter.v1` (236e1f57-7ef5-455a-82a6-8ff6b85d8849, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PreventionDamageStaticSourceIncarnationCounterV1Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modification: Value,
    pub schema_version: i64,
}

pub fn parse_prevention_damage_static_source_incarnation_counter_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PreventionDamageStaticSourceIncarnationCounterV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        PREVENTION_DAMAGE_STATIC_SOURCE_INCARNATION_COUNTER_V1_KEYS,
        ("handler_id", "prevention.damage.static-source-incarnation-counter.v1"),
        "prevention.damage.static-source-incarnation-counter.v1",
    )
}

// 16. `casting.megamorph.fixed-mana.v1` (2373e035-25f7-473a-9386-2093f77d3f94, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingMegamorphFixedManaV1Spec {
    pub event: String,
    pub face_down_method: Value,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_casting_megamorph_fixed_mana_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CastingMegamorphFixedManaV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CASTING_MEGAMORPH_FIXED_MANA_V1_KEYS,
        ("handler_id", "casting.megamorph.fixed-mana.v1"),
        "casting.megamorph.fixed-mana.v1",
    )
}

// 17. `p2_b5_05_cantankerous_captain` (2375e6e4-bea2-4fa2-b0d5-467e3076962c, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B505CantankerousCaptainSpec {
    pub op: String,
    pub p2_b5_05_version: i64,
    pub player: String,
}

pub fn parse_p2_b5_05_cantankerous_captain_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<P2B505CantankerousCaptainSpec> {
    parse_strict_typed(
        schema_version,
        value,
        P2_B5_05_CANTANKEROUS_CAPTAIN_KEYS,
        ("op", "p2_b5_05_cantankerous_captain"),
        "p2_b5_05_cantankerous_captain",
    )
}

// 18. `activation.catalog.pinned.v1__237758f3` (237758f3-84b2-4e5b-a2c7-b28c893e2790, `ability:ab3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1237758f3Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_237758f3_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1237758f3Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_237758F3_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__237758f3",
    )
}

// 19. `activation.catalog.pinned.v1__2378d6fc` (2378d6fc-b6ba-4a44-b951-5698ed507e4c, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV12378d6fcSpec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_2378d6fc_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV12378d6fcSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_2378D6FC_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__2378d6fc",
    )
}

// 20. `ability.static.enchant.v1` (237b87f4-783b-40ac-9fcf-4ae76a33229d, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticEnchantV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_enchant_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticEnchantV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_STATIC_ENCHANT_V1_KEYS,
        ("handler_id", "ability.static.enchant.v1"),
        "ability.static.enchant.v1",
    )
}

// 21. `ability.activated.self-zone-move.v1` (23820b45-2f3a-4b6e-99ea-d84caccb7e37, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedSelfZoneMoveV1Spec {
    pub event: String,
    pub handler_id: String,
    pub r#move: Value,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_ability_activated_self_zone_move_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedSelfZoneMoveV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_ACTIVATED_SELF_ZONE_MOVE_V1_KEYS,
        ("handler_id", "ability.activated.self-zone-move.v1"),
        "ability.activated.self-zone-move.v1",
    )
}

// 22. `casting.additional.paid-entry-copy.v1` (23878990-dcbd-4a2a-b4f7-ee7edb396c71, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingAdditionalPaidEntryCopyV1Spec {
    pub event: String,
    pub handler_id: String,
    pub paid_copy: Value,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_casting_additional_paid_entry_copy_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CastingAdditionalPaidEntryCopyV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CASTING_ADDITIONAL_PAID_ENTRY_COPY_V1_KEYS,
        ("handler_id", "casting.additional.paid-entry-copy.v1"),
        "casting.additional.paid-entry-copy.v1",
    )
}

// 23. `counter_stack_target` (23917517-7561-45b3-b156-77cd2f340466, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterStackTargetSpec {
    pub counter_if_shares_color_with_controlled_creature_version: i64,
    pub op: String,
    pub stack: String,
}

pub fn parse_counter_stack_target_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CounterStackTargetSpec> {
    parse_strict_typed(
        schema_version,
        value,
        COUNTER_STACK_TARGET_KEYS,
        ("op", "counter_stack_target"),
        "counter_stack_target",
    )
}

// 24. `move_if_in_zone` (2392a41a-59d3-4749-be94-4d9df0af9c4c, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MoveIfInZoneSpec {
    pub card: String,
    pub components: String,
    pub composition: String,
    pub destination: String,
    pub event_library_move_version: i64,
    pub expected_zone_change_counter: String,
    pub from: String,
    pub op: String,
    pub owner: String,
    pub position: String,
    pub shuffle: bool,
}

pub fn parse_move_if_in_zone_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<MoveIfInZoneSpec> {
    parse_strict_typed(
        schema_version,
        value,
        MOVE_IF_IN_ZONE_KEYS,
        ("op", "move_if_in_zone"),
        "move_if_in_zone",
    )
}

// 25. `activation.catalog.pinned.v1__2396299a` (2396299a-c031-4020-b13e-1f9bf9d64511, `ability:ab4`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV12396299aSpec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_2396299a_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV12396299aSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_2396299A_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__2396299a",
    )
}

// 26. `ability.activated.mana.selected-cost.v3` (239fea8d-c49d-40bc-96e1-b84d328a0e1e, `ability:ab1`)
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

// 27. `ability.static.trigger-participation.v2` (23a79523-4be0-4d17-80aa-5ea024cb3463, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticTriggerParticipationV2Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_trigger_participation_v2_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticTriggerParticipationV2Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_STATIC_TRIGGER_PARTICIPATION_V2_KEYS,
        ("handler_id", "ability.static.trigger-participation.v2"),
        "ability.static.trigger-participation.v2",
    )
}

// 28. `time_travel` (23af0a0a-1d12-47c7-b191-2bd3f84eea93, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TimeTravelSpec {
    pub op: String,
}

pub fn parse_time_travel_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<TimeTravelSpec> {
    parse_strict_typed(
        schema_version,
        value,
        TIME_TRAVEL_KEYS,
        ("op", "time_travel"),
        "time_travel",
    )
}

// 29. `choose_cards_apnap` (23b7fd18-3129-448f-881f-947ba988f98d, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseCardsApnapSpec {
    pub actor: String,
    pub count: i64,
    pub hidden: bool,
    pub op: String,
    pub players: Value,
    pub predicate: Value,
    pub prompt: String,
    pub target: String,
    pub then: String,
    pub zone: String,
}

pub fn parse_choose_cards_apnap_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseCardsApnapSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CHOOSE_CARDS_APNAP_KEYS,
        ("op", "choose_cards_apnap"),
        "choose_cards_apnap",
    )
}

// 30. `continuous.characteristics.fixed-query-grant.v1` (23bd166b-d766-4d03-8016-6708481d2195, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedQueryGrantV1Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
}

pub fn parse_continuous_characteristics_fixed_query_grant_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousCharacteristicsFixedQueryGrantV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CONTINUOUS_CHARACTERISTICS_FIXED_QUERY_GRANT_V1_KEYS,
        ("handler_id", "continuous.characteristics.fixed-query-grant.v1"),
        "continuous.characteristics.fixed-query-grant.v1",
    )
}

// 31. `place_counters_on_targets` (23c75386-8011-4ee4-97e2-eaafeb20b788, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersOnTargetsSpec {
    pub amount: Value,
    pub cards: String,
    pub counter: String,
    pub maximum_targets: i64,
    pub op: String,
    pub schema_version: i64,
    pub source: String,
}

pub fn parse_place_counters_on_targets_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PlaceCountersOnTargetsSpec> {
    parse_strict_typed(
        schema_version,
        value,
        PLACE_COUNTERS_ON_TARGETS_KEYS,
        ("op", "place_counters_on_targets"),
        "place_counters_on_targets",
    )
}

// 32. `activation.catalog.pinned.v1__23c881f8` (23c881f8-37c7-4899-890e-9f6e26f9f560, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV123c881f8Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_23c881f8_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV123c881f8Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_23C881F8_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__23c881f8",
    )
}

// 33. `recycle_graveyards_into_libraries` (23d3e5fe-3f82-44cf-91a1-6646a12a0255, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RecycleGraveyardsIntoLibrariesSpec {
    pub op: String,
    pub player: String,
    pub recycling: Value,
}

pub fn parse_recycle_graveyards_into_libraries_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<RecycleGraveyardsIntoLibrariesSpec> {
    parse_strict_typed(
        schema_version,
        value,
        RECYCLE_GRAVEYARDS_INTO_LIBRARIES_KEYS,
        ("op", "recycle_graveyards_into_libraries"),
        "recycle_graveyards_into_libraries",
    )
}

// 34. `apply_source_characteristics_until_end_of_turn` (23d5d43c-ec78-42dd-a53e-a1ee91c94b1d, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpec {
    pub base_power: Value,
    pub base_toughness: Value,
    pub card: String,
    pub keywords: Value,
    pub op: String,
    pub power: i64,
    pub set_card_types: Value,
    pub set_colors: Value,
    pub set_subtypes: Value,
    pub toughness: i64,
}

pub fn parse_apply_source_characteristics_until_end_of_turn_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    parse_strict_typed(
        schema_version,
        value,
        APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_KEYS,
        ("op", "apply_source_characteristics_until_end_of_turn"),
        "apply_source_characteristics_until_end_of_turn",
    )
}

// 35. `activation.catalog.pinned.v1__23ea480c` (23ea480c-99e3-4cbf-8d24-9ea92230f57b, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV123ea480cSpec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_23ea480c_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV123ea480cSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_23EA480C_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__23ea480c",
    )
}

// 36. `set_life_total` (23ecb4bb-b295-46f5-9fd8-a4c66ce80c23, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SetLifeTotalSpec {
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub value: Value,
}

pub fn parse_set_life_total_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SetLifeTotalSpec> {
    parse_strict_typed(
        schema_version,
        value,
        SET_LIFE_TOTAL_KEYS,
        ("op", "set_life_total"),
        "set_life_total",
    )
}

// 37. `prevention.damage.noncombat_life_gain.v1` (23ef92b0-2298-4e8d-bf64-46d096c84a9d, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PreventionDamageNoncombatLifeGainV1Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modification: Value,
    pub schema_version: i64,
}

pub fn parse_prevention_damage_noncombat_life_gain_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PreventionDamageNoncombatLifeGainV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        PREVENTION_DAMAGE_NONCOMBAT_LIFE_GAIN_V1_KEYS,
        ("handler_id", "prevention.damage.noncombat_life_gain.v1"),
        "prevention.damage.noncombat_life_gain.v1",
    )
}

// 38. `damage` (23f86ee2-b1e3-45c2-bfd5-044919033922, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageSpec {
    pub amount: Value,
    pub op: String,
    pub source: String,
    pub target: String,
}

pub fn parse_damage_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DamageSpec> {
    parse_strict_typed(
        schema_version,
        value,
        DAMAGE_KEYS,
        ("op", "damage"),
        "damage",
    )
}

// 39. `ability.activated.mana.fixed-output.v1` (23f93411-f83c-4ed2-abed-99cf905f7d7f, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_activated_mana_fixed_output_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityActivatedManaFixedOutputV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS,
        ("handler_id", "ability.activated.mana.fixed-output.v1"),
        "ability.activated.mana.fixed-output.v1",
    )
}

// 40. `activation.catalog.pinned.v1__23f9bee4` (23f9bee4-ac7e-4828-82c0-576fee0d29b7, `ability:ab1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV123f9bee4Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_23f9bee4_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV123f9bee4Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_23F9BEE4_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__23f9bee4",
    )
}

// 41. `investigate_sequential` (24038629-7c12-45ef-8ec4-0d2bb3e2265c, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct InvestigateSequentialSpec {
    pub controller: String,
    pub count: Value,
    pub op: String,
    pub schema_version: i64,
}

pub fn parse_investigate_sequential_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<InvestigateSequentialSpec> {
    parse_strict_typed(
        schema_version,
        value,
        INVESTIGATE_SEQUENTIAL_KEYS,
        ("op", "investigate_sequential"),
        "investigate_sequential",
    )
}

// 42. `activation.catalog.pinned.v1__240f0835` (240f0835-36af-4ad8-9336-d6d3d816d293, `ability:ab3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1240f0835Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_activation_catalog_pinned_v1_240f0835_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActivationCatalogPinnedV1240f0835Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTIVATION_CATALOG_PINNED_V1_240F0835_KEYS,
        ("handler_id", "activation.catalog.pinned.v1"),
        "activation.catalog.pinned.v1__240f0835",
    )
}

// 43. `mill` (241117a0-8305-48bb-9cb9-9b01e86e08f7, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MillSpec {
    pub count: Value,
    pub op: String,
    pub player: String,
}

pub fn parse_mill_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<MillSpec> {
    parse_strict_typed(
        schema_version,
        value,
        MILL_KEYS,
        ("op", "mill"),
        "mill",
    )
}

// 44. `continuous.ability.fixed-query-keyword-grant.v1` (242dfae4-504c-45d4-9a49-f7ab515fd23a, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryKeywordGrantV1Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
}

pub fn parse_continuous_ability_fixed_query_keyword_grant_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousAbilityFixedQueryKeywordGrantV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CONTINUOUS_ABILITY_FIXED_QUERY_KEYWORD_GRANT_V1_KEYS,
        ("handler_id", "continuous.ability.fixed-query-keyword-grant.v1"),
        "continuous.ability.fixed-query-keyword-grant.v1",
    )
}

// 45. `p2_b5_58_sahagin_trigger` (24310f49-2156-4c0d-b3b1-40ca3182474f, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B558SahaginTriggerSpec {
    pub op: String,
    pub p2_b5_58_version: i64,
    pub player: String,
}

pub fn parse_p2_b5_58_sahagin_trigger_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<P2B558SahaginTriggerSpec> {
    parse_strict_typed(
        schema_version,
        value,
        P2_B5_58_SAHAGIN_TRIGGER_KEYS,
        ("op", "p2_b5_58_sahagin_trigger"),
        "p2_b5_58_sahagin_trigger",
    )
}

// ---------------------------------------------------------------------------
// Unified Dispatcher
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2924Spec {
    ContinuousCharacteristicsGraveyardPublicStateV1(ContinuousCharacteristicsGraveyardPublicStateV1Spec),
    ActivationCatalogPinnedV1(ActivationCatalogPinnedV1Spec),
    AbilityStaticLandwalkBlockPermissionV1(AbilityStaticLandwalkBlockPermissionV1Spec),
    ExilePublicGraveyardTargets(ExilePublicGraveyardTargetsSpec),
    ReplacementZoneTributeEntryV1(ReplacementZoneTributeEntryV1Spec),
    AbilityStaticQueryPowerToughnessDefinitionV1(AbilityStaticQueryPowerToughnessDefinitionV1Spec),
    CumulativeUpkeep(CumulativeUpkeepSpec),
    Draw(DrawSpec),
    ActivationCatalogPinnedV1234ff22f(ActivationCatalogPinnedV1234ff22fSpec),
    Draw235e3231(Draw235e3231Spec),
    ContinuousAnthemFixedQueryV2(ContinuousAnthemFixedQueryV2Spec),
    ModifyStatsUntilEndOfTurn(ModifyStatsUntilEndOfTurnSpec),
    CreateToken(CreateTokenSpec),
    RuleCascadeLandTappedV1(RuleCascadeLandTappedV1Spec),
    PreventionDamageStaticSourceIncarnationCounterV1(PreventionDamageStaticSourceIncarnationCounterV1Spec),
    CastingMegamorphFixedManaV1(CastingMegamorphFixedManaV1Spec),
    P2B505CantankerousCaptain(P2B505CantankerousCaptainSpec),
    ActivationCatalogPinnedV1237758f3(ActivationCatalogPinnedV1237758f3Spec),
    ActivationCatalogPinnedV12378d6fc(ActivationCatalogPinnedV12378d6fcSpec),
    AbilityStaticEnchantV1(AbilityStaticEnchantV1Spec),
    AbilityActivatedSelfZoneMoveV1(AbilityActivatedSelfZoneMoveV1Spec),
    CastingAdditionalPaidEntryCopyV1(CastingAdditionalPaidEntryCopyV1Spec),
    CounterStackTarget(CounterStackTargetSpec),
    MoveIfInZone(MoveIfInZoneSpec),
    ActivationCatalogPinnedV12396299a(ActivationCatalogPinnedV12396299aSpec),
    AbilityActivatedManaSelectedCostV3(AbilityActivatedManaSelectedCostV3Spec),
    AbilityStaticTriggerParticipationV2(AbilityStaticTriggerParticipationV2Spec),
    TimeTravel(TimeTravelSpec),
    ChooseCardsApnap(ChooseCardsApnapSpec),
    ContinuousCharacteristicsFixedQueryGrantV1(ContinuousCharacteristicsFixedQueryGrantV1Spec),
    PlaceCountersOnTargets(PlaceCountersOnTargetsSpec),
    ActivationCatalogPinnedV123c881f8(ActivationCatalogPinnedV123c881f8Spec),
    RecycleGraveyardsIntoLibraries(RecycleGraveyardsIntoLibrariesSpec),
    ApplySourceCharacteristicsUntilEndOfTurn(ApplySourceCharacteristicsUntilEndOfTurnSpec),
    ActivationCatalogPinnedV123ea480c(ActivationCatalogPinnedV123ea480cSpec),
    SetLifeTotal(SetLifeTotalSpec),
    PreventionDamageNoncombatLifeGainV1(PreventionDamageNoncombatLifeGainV1Spec),
    Damage(DamageSpec),
    AbilityActivatedManaFixedOutputV1(AbilityActivatedManaFixedOutputV1Spec),
    ActivationCatalogPinnedV123f9bee4(ActivationCatalogPinnedV123f9bee4Spec),
    InvestigateSequential(InvestigateSequentialSpec),
    ActivationCatalogPinnedV1240f0835(ActivationCatalogPinnedV1240f0835Spec),
    Mill(MillSpec),
    ContinuousAbilityFixedQueryKeywordGrantV1(ContinuousAbilityFixedQueryKeywordGrantV1Spec),
    P2B558SahaginTrigger(P2B558SahaginTriggerSpec),
}

pub fn dispatch_w8_bulk_2_9_24(
    schema_version: u16,
    family_key: &str,
    value: &Value,
) -> LoweringResult<Option<W8Bulk2924Spec>> {
    require_schema_v6(schema_version, "w8_bulk_2_9_24")?;
    match family_key {
        "continuous.characteristics.graveyard-public-state.v1" => Ok(Some(W8Bulk2924Spec::ContinuousCharacteristicsGraveyardPublicStateV1(parse_continuous_characteristics_graveyard_public_state_v1_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1" => Ok(Some(W8Bulk2924Spec::ActivationCatalogPinnedV1(parse_activation_catalog_pinned_v1_spec(schema_version, value)?))),
        "ability.static.landwalk-block-permission.v1" => Ok(Some(W8Bulk2924Spec::AbilityStaticLandwalkBlockPermissionV1(parse_ability_static_landwalk_block_permission_v1_spec(schema_version, value)?))),
        "exile_public_graveyard_targets" => Ok(Some(W8Bulk2924Spec::ExilePublicGraveyardTargets(parse_exile_public_graveyard_targets_spec(schema_version, value)?))),
        "replacement.zone.tribute-entry.v1" => Ok(Some(W8Bulk2924Spec::ReplacementZoneTributeEntryV1(parse_replacement_zone_tribute_entry_v1_spec(schema_version, value)?))),
        "ability.static.query-power-toughness-definition.v1" => Ok(Some(W8Bulk2924Spec::AbilityStaticQueryPowerToughnessDefinitionV1(parse_ability_static_query_power_toughness_definition_v1_spec(schema_version, value)?))),
        "cumulative_upkeep" => Ok(Some(W8Bulk2924Spec::CumulativeUpkeep(parse_cumulative_upkeep_spec(schema_version, value)?))),
        "draw" => Ok(Some(W8Bulk2924Spec::Draw(parse_draw_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__234ff22f" => Ok(Some(W8Bulk2924Spec::ActivationCatalogPinnedV1234ff22f(parse_activation_catalog_pinned_v1_234ff22f_spec(schema_version, value)?))),
        "draw__235e3231" => Ok(Some(W8Bulk2924Spec::Draw235e3231(parse_draw_235e3231_spec(schema_version, value)?))),
        "continuous.anthem.fixed-query.v2" => Ok(Some(W8Bulk2924Spec::ContinuousAnthemFixedQueryV2(parse_continuous_anthem_fixed_query_v2_spec(schema_version, value)?))),
        "modify_stats_until_end_of_turn" => Ok(Some(W8Bulk2924Spec::ModifyStatsUntilEndOfTurn(parse_modify_stats_until_end_of_turn_spec(schema_version, value)?))),
        "create_token" => Ok(Some(W8Bulk2924Spec::CreateToken(parse_create_token_spec(schema_version, value)?))),
        "rule.cascade.land-tapped.v1" => Ok(Some(W8Bulk2924Spec::RuleCascadeLandTappedV1(parse_rule_cascade_land_tapped_v1_spec(schema_version, value)?))),
        "prevention.damage.static-source-incarnation-counter.v1" => Ok(Some(W8Bulk2924Spec::PreventionDamageStaticSourceIncarnationCounterV1(parse_prevention_damage_static_source_incarnation_counter_v1_spec(schema_version, value)?))),
        "casting.megamorph.fixed-mana.v1" => Ok(Some(W8Bulk2924Spec::CastingMegamorphFixedManaV1(parse_casting_megamorph_fixed_mana_v1_spec(schema_version, value)?))),
        "p2_b5_05_cantankerous_captain" => Ok(Some(W8Bulk2924Spec::P2B505CantankerousCaptain(parse_p2_b5_05_cantankerous_captain_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__237758f3" => Ok(Some(W8Bulk2924Spec::ActivationCatalogPinnedV1237758f3(parse_activation_catalog_pinned_v1_237758f3_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__2378d6fc" => Ok(Some(W8Bulk2924Spec::ActivationCatalogPinnedV12378d6fc(parse_activation_catalog_pinned_v1_2378d6fc_spec(schema_version, value)?))),
        "ability.static.enchant.v1" => Ok(Some(W8Bulk2924Spec::AbilityStaticEnchantV1(parse_ability_static_enchant_v1_spec(schema_version, value)?))),
        "ability.activated.self-zone-move.v1" => Ok(Some(W8Bulk2924Spec::AbilityActivatedSelfZoneMoveV1(parse_ability_activated_self_zone_move_v1_spec(schema_version, value)?))),
        "casting.additional.paid-entry-copy.v1" => Ok(Some(W8Bulk2924Spec::CastingAdditionalPaidEntryCopyV1(parse_casting_additional_paid_entry_copy_v1_spec(schema_version, value)?))),
        "counter_stack_target" => Ok(Some(W8Bulk2924Spec::CounterStackTarget(parse_counter_stack_target_spec(schema_version, value)?))),
        "move_if_in_zone" => Ok(Some(W8Bulk2924Spec::MoveIfInZone(parse_move_if_in_zone_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__2396299a" => Ok(Some(W8Bulk2924Spec::ActivationCatalogPinnedV12396299a(parse_activation_catalog_pinned_v1_2396299a_spec(schema_version, value)?))),
        "ability.activated.mana.selected-cost.v3" => Ok(Some(W8Bulk2924Spec::AbilityActivatedManaSelectedCostV3(parse_ability_activated_mana_selected_cost_v3_spec(schema_version, value)?))),
        "ability.static.trigger-participation.v2" => Ok(Some(W8Bulk2924Spec::AbilityStaticTriggerParticipationV2(parse_ability_static_trigger_participation_v2_spec(schema_version, value)?))),
        "time_travel" => Ok(Some(W8Bulk2924Spec::TimeTravel(parse_time_travel_spec(schema_version, value)?))),
        "choose_cards_apnap" => Ok(Some(W8Bulk2924Spec::ChooseCardsApnap(parse_choose_cards_apnap_spec(schema_version, value)?))),
        "continuous.characteristics.fixed-query-grant.v1" => Ok(Some(W8Bulk2924Spec::ContinuousCharacteristicsFixedQueryGrantV1(parse_continuous_characteristics_fixed_query_grant_v1_spec(schema_version, value)?))),
        "place_counters_on_targets" => Ok(Some(W8Bulk2924Spec::PlaceCountersOnTargets(parse_place_counters_on_targets_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__23c881f8" => Ok(Some(W8Bulk2924Spec::ActivationCatalogPinnedV123c881f8(parse_activation_catalog_pinned_v1_23c881f8_spec(schema_version, value)?))),
        "recycle_graveyards_into_libraries" => Ok(Some(W8Bulk2924Spec::RecycleGraveyardsIntoLibraries(parse_recycle_graveyards_into_libraries_spec(schema_version, value)?))),
        "apply_source_characteristics_until_end_of_turn" => Ok(Some(W8Bulk2924Spec::ApplySourceCharacteristicsUntilEndOfTurn(parse_apply_source_characteristics_until_end_of_turn_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__23ea480c" => Ok(Some(W8Bulk2924Spec::ActivationCatalogPinnedV123ea480c(parse_activation_catalog_pinned_v1_23ea480c_spec(schema_version, value)?))),
        "set_life_total" => Ok(Some(W8Bulk2924Spec::SetLifeTotal(parse_set_life_total_spec(schema_version, value)?))),
        "prevention.damage.noncombat_life_gain.v1" => Ok(Some(W8Bulk2924Spec::PreventionDamageNoncombatLifeGainV1(parse_prevention_damage_noncombat_life_gain_v1_spec(schema_version, value)?))),
        "damage" => Ok(Some(W8Bulk2924Spec::Damage(parse_damage_spec(schema_version, value)?))),
        "ability.activated.mana.fixed-output.v1" => Ok(Some(W8Bulk2924Spec::AbilityActivatedManaFixedOutputV1(parse_ability_activated_mana_fixed_output_v1_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__23f9bee4" => Ok(Some(W8Bulk2924Spec::ActivationCatalogPinnedV123f9bee4(parse_activation_catalog_pinned_v1_23f9bee4_spec(schema_version, value)?))),
        "investigate_sequential" => Ok(Some(W8Bulk2924Spec::InvestigateSequential(parse_investigate_sequential_spec(schema_version, value)?))),
        "activation.catalog.pinned.v1__240f0835" => Ok(Some(W8Bulk2924Spec::ActivationCatalogPinnedV1240f0835(parse_activation_catalog_pinned_v1_240f0835_spec(schema_version, value)?))),
        "mill" => Ok(Some(W8Bulk2924Spec::Mill(parse_mill_spec(schema_version, value)?))),
        "continuous.ability.fixed-query-keyword-grant.v1" => Ok(Some(W8Bulk2924Spec::ContinuousAbilityFixedQueryKeywordGrantV1(parse_continuous_ability_fixed_query_keyword_grant_v1_spec(schema_version, value)?))),
        "p2_b5_58_sahagin_trigger" => Ok(Some(W8Bulk2924Spec::P2B558SahaginTrigger(parse_p2_b5_58_sahagin_trigger_spec(schema_version, value)?))),
        _ => Ok(None),
    }
}

// ---------------------------------------------------------------------------
// Unit Tests (10 total)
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
        let payload = sample_payload(r##"{"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.graveyard-public-state.v1", "modifier": {"add_abilities": ["Flying"], "power": 0, "toughness": 0}, "schema_version": 1, "source_condition": {"amount": 1, "counter_name": null, "kind": "query_count_at_least", "predicate": null, "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": ["island"], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["land"], "types_any": [], "zones": ["battlefield"]}, "schema_version": 1, "scope": "controller_zone"}, "schema_version": 2}, "target": {"exclude_source": false, "kind": "fixed_query", "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "target_controller": "source_controller", "types_all": []}}"##);
        assert!(parse_continuous_characteristics_graveyard_public_state_v1_spec(5, &payload).is_err());
        assert!(dispatch_w8_bulk_2_9_24(0, "continuous.characteristics.graveyard-public-state.v1", &payload).is_err());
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
    fn rejects_unknown_extra_and_missing_fields() {
        let mut extra = sample_payload(r##"{"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.graveyard-public-state.v1", "modifier": {"add_abilities": ["Flying"], "power": 0, "toughness": 0}, "schema_version": 1, "source_condition": {"amount": 1, "counter_name": null, "kind": "query_count_at_least", "predicate": null, "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": ["island"], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["land"], "types_any": [], "zones": ["battlefield"]}, "schema_version": 1, "scope": "controller_zone"}, "schema_version": 2}, "target": {"exclude_source": false, "kind": "fixed_query", "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "target_controller": "source_controller", "types_all": []}}"##);
        extra.as_object_mut().unwrap().insert("__unexpected__".to_string(), json!(true));
        assert!(parse_continuous_characteristics_graveyard_public_state_v1_spec(6, &extra).is_err());
        let mut missing = sample_payload(r##"{"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.graveyard-public-state.v1", "modifier": {"add_abilities": ["Flying"], "power": 0, "toughness": 0}, "schema_version": 1, "source_condition": {"amount": 1, "counter_name": null, "kind": "query_count_at_least", "predicate": null, "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": ["island"], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["land"], "types_any": [], "zones": ["battlefield"]}, "schema_version": 1, "scope": "controller_zone"}, "schema_version": 2}, "target": {"exclude_source": false, "kind": "fixed_query", "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "target_controller": "source_controller", "types_all": []}}"##);
        missing.as_object_mut().unwrap().remove("handler_id");
        assert!(parse_continuous_characteristics_graveyard_public_state_v1_spec(6, &missing).is_err());
    }

    #[test]
    fn rejects_mismatched_tag_value() {
        let mut payload = sample_payload(r##"{"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.graveyard-public-state.v1", "modifier": {"add_abilities": ["Flying"], "power": 0, "toughness": 0}, "schema_version": 1, "source_condition": {"amount": 1, "counter_name": null, "kind": "query_count_at_least", "predicate": null, "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": ["island"], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["land"], "types_any": [], "zones": ["battlefield"]}, "schema_version": 1, "scope": "controller_zone"}, "schema_version": 2}, "target": {"exclude_source": false, "kind": "fixed_query", "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "target_controller": "source_controller", "types_all": []}}"##);
        payload.as_object_mut().unwrap().insert("handler_id".to_string(), json!("__wrong_tag__"));
        assert!(parse_continuous_characteristics_graveyard_public_state_v1_spec(6, &payload).is_err());
    }

    #[test]
    fn rejects_non_object_and_ignores_unknown_dispatch_key() {
        assert!(parse_continuous_characteristics_graveyard_public_state_v1_spec(6, &json!([1, 2, 3])).is_err());
        assert_eq!(dispatch_w8_bulk_2_9_24(6, "__unknown_key__", &json!({})).unwrap(), None);
    }

    #[test]
    fn parses_and_dispatches_families_01_to_09() {
        let p = sample_payload(r##"{"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.graveyard-public-state.v1", "modifier": {"add_abilities": ["Flying"], "power": 0, "toughness": 0}, "schema_version": 1, "source_condition": {"amount": 1, "counter_name": null, "kind": "query_count_at_least", "predicate": null, "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": ["island"], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["land"], "types_any": [], "zones": ["battlefield"]}, "schema_version": 1, "scope": "controller_zone"}, "schema_version": 2}, "target": {"exclude_source": false, "kind": "fixed_query", "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "target_controller": "source_controller", "types_all": []}}"##);
        let spec = parse_continuous_characteristics_graveyard_public_state_v1_spec(6, &p).expect("continuous.characteristics.graveyard-public-state.v1");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "continuous.characteristics.graveyard-public-state.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::ContinuousCharacteristicsGraveyardPublicStateV1(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab3", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "23270e4a-a222-4ffb-a946-d0e20d665187:ability:ab3", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{2}{R}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Zacama deals 3 damage to target creature.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 2, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 1, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{2}{R}: Zacama deals 3 damage to target creature.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": {"categories": ["permanent"], "count": 1, "types_any": ["creature"], "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_spec(6, &p).expect("activation.catalog.pinned.v1");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "activation.catalog.pinned.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::ActivationCatalogPinnedV1(spec));
        let p = sample_payload(r##"{"event": "characteristics.evaluate", "fragment": {"kind": "landwalk_block_permission", "value": {"keyword": "plainswalk", "schema_version": 1, "scope": "global"}}, "handler_id": "ability.static.landwalk-block-permission.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_landwalk_block_permission_v1_spec(6, &p).expect("ability.static.landwalk-block-permission.v1");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "ability.static.landwalk-block-permission.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::AbilityStaticLandwalkBlockPermissionV1(spec));
        let p = sample_payload(r##"{"cards": "$targets", "followup": {"outcome": "create_one_food", "schema_version": 1, "scope": "one"}, "maximum_targets": 1, "op": "exile_public_graveyard_targets"}"##);
        let spec = parse_exile_public_graveyard_targets_spec(6, &p).expect("exile_public_graveyard_targets");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "exile_public_graveyard_targets", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::ExilePublicGraveyardTargets(spec));
        let p = sample_payload(r##"{"amount": 3, "event": "zone.change", "handler_id": "replacement.zone.tribute-entry.v1", "link_id": "tribute", "schema_version": 1}"##);
        let spec = parse_replacement_zone_tribute_entry_v1_spec(6, &p).expect("replacement.zone.tribute-entry.v1");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "replacement.zone.tribute-entry.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::ReplacementZoneTributeEntryV1(spec));
        let p = sample_payload(r##"{"event": "continuous", "fragment": {"kind": "query_power_toughness_definition", "value": {"define_power": true, "define_toughness": true, "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": ["cleric"], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["battlefield"]}, "schema_version": 1, "scope": "all_zones"}, "schema_version": 1}}, "handler_id": "ability.static.query-power-toughness-definition.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_query_power_toughness_definition_v1_spec(6, &p).expect("ability.static.query-power-toughness-definition.v1");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "ability.static.query-power-toughness-definition.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::AbilityStaticQueryPowerToughnessDefinitionV1(spec));
        let p = sample_payload(r##"{"cost_per_counter": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0}, "op": "cumulative_upkeep", "player": "$controller", "source": "$source"}"##);
        let spec = parse_cumulative_upkeep_spec(6, &p).expect("cumulative_upkeep");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "cumulative_upkeep", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::CumulativeUpkeep(spec));
        let p = sample_payload(r##"{"count": {"binding_id": null, "characteristic": null, "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "cast_mana_color_count", "schema_version": 6}, "op": "draw", "player": "$target_group.clause_0.0", "private": true}"##);
        let spec = parse_draw_spec(6, &p).expect("draw");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "draw", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::Draw(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2-reconfigure-attach", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "234ff22f-2ff1-4a73-a7c5-e9c53557c4c6:ability:ab2-reconfigure-attach", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{2}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Attach this permanent to another target creature you control.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "Reconfigure {2} ({2}: Attach to target creature you control; or unattach from a creature. Reconfigure only as a sorcery. While attached, this isn't a creature.)", "reconfigure": true, "sacrifice_source": false, "schema_version": 1, "sorcery_speed": true, "tap_source": false, "target_schema": {"categories": ["permanent"], "controller": "you", "count": 1, "creature": true, "source_exclusion": true, "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "requires_complete_card_program": true, "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_234ff22f_spec(6, &p).expect("activation.catalog.pinned.v1__234ff22f");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "activation.catalog.pinned.v1__234ff22f", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::ActivationCatalogPinnedV1234ff22f(spec));
    }

    #[test]
    fn parses_and_dispatches_families_10_to_18() {
        let p = sample_payload(r##"{"count": 1, "op": "draw", "player": "$gift_recipient", "private": true}"##);
        let spec = parse_draw_235e3231_spec(6, &p).expect("draw__235e3231");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "draw__235e3231", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::Draw235e3231(spec));
        let p = sample_payload(r##"{"condition": {"exclude_source": false, "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": ["flying"], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "target_controller": "source_controller"}, "event": "characteristics.evaluate", "handler_id": "continuous.anthem.fixed-query.v2", "modifier": {"power": 1, "toughness": 1}, "schema_version": 2}"##);
        let spec = parse_continuous_anthem_fixed_query_v2_spec(6, &p).expect("continuous.anthem.fixed-query.v2");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "continuous.anthem.fixed-query.v2", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::ContinuousAnthemFixedQueryV2(spec));
        let p = sample_payload(r##"{"card": "$target.0", "op": "modify_stats_until_end_of_turn", "power": {"coefficient": 1, "kind": "public_query_effect_amount", "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["graveyard"]}, "schema_version": 1, "scope": "controller_zone"}, "schema_version": 1}, "toughness": {"coefficient": 1, "kind": "public_query_effect_amount", "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["graveyard"]}, "schema_version": 1, "scope": "controller_zone"}, "schema_version": 1}}"##);
        let spec = parse_modify_stats_until_end_of_turn_spec(6, &p).expect("modify_stats_until_end_of_turn");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "modify_stats_until_end_of_turn", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::ModifyStatsUntilEndOfTurn(spec));
        let p = sample_payload(r##"{"characteristics": {"colors": ["G"], "literal_token_name_version": 1, "power": "3", "toughness": "3", "type_line": "Token Creature — Centaur"}, "controller": "$controller", "name": "Centaur Token", "op": "create_token", "quantity": 1}"##);
        let spec = parse_create_token_spec(6, &p).expect("create_token");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "create_token", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::CreateToken(spec));
        let p = sample_payload(r##"{"event": "cascade.after-exile", "handler_id": "rule.cascade.land-tapped.v1", "requires_complete_card_program": true, "schema_version": 1}"##);
        let spec = parse_rule_cascade_land_tapped_v1_spec(6, &p).expect("rule.cascade.land-tapped.v1");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "rule.cascade.land-tapped.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::RuleCascadeLandTappedV1(spec));
        let p = sample_payload(r##"{"condition": {"scopes": [{"damage_kind": "any", "scope": {"excluded_source_ref": null, "excluded_target_ref": null, "source_characteristics_all": [], "source_characteristics_any": [], "source_characteristics_none": [], "source_colors_any": [], "source_colors_none": [], "source_controller_relation": "any", "source_ref": null, "target_characteristics_all": [], "target_characteristics_any": [], "target_characteristics_none": [], "target_controller_relation": "source_controller", "target_kinds": ["player"], "target_ref": null}, "source_controller_turn_only": false}]}, "event": "damage", "handler_id": "prevention.damage.static-source-incarnation-counter.v1", "modification": {"amount": "all"}, "schema_version": 1}"##);
        let spec = parse_prevention_damage_static_source_incarnation_counter_v1_spec(6, &p).expect("prevention.damage.static-source-incarnation-counter.v1");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "prevention.damage.static-source-incarnation-counter.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::PreventionDamageStaticSourceIncarnationCounterV1(spec));
        let p = sample_payload(r##"{"event": "megamorph.action", "face_down_method": {"method": "megamorph", "requirements": {"B": 0, "C": 0, "G": 2, "GENERIC": 3, "R": 0, "U": 0, "W": 0}, "schema_version": 1}, "handler_id": "casting.megamorph.fixed-mana.v1", "requires_complete_card_program": true, "schema_version": 1}"##);
        let spec = parse_casting_megamorph_fixed_mana_v1_spec(6, &p).expect("casting.megamorph.fixed-mana.v1");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "casting.megamorph.fixed-mana.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::CastingMegamorphFixedManaV1(spec));
        let p = sample_payload(r##"{"op": "p2_b5_05_cantankerous_captain", "p2_b5_05_version": 1, "player": "$controller"}"##);
        let spec = parse_p2_b5_05_cantankerous_captain_spec(6, &p).expect("p2_b5_05_cantankerous_captain");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "p2_b5_05_cantankerous_captain", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::P2B505CantankerousCaptain(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab3", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": null, "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{3}, Exile this card from your graveyard", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Draw a card.", "energy_payment": 0, "exile_source": true, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 2, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 3, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "Max speed — {3}, Exile this card from your graveyard: Draw a card.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["graveyard"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_237758f3_spec(6, &p).expect("activation.catalog.pinned.v1__237758f3");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "activation.catalog.pinned.v1__237758f3", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::ActivationCatalogPinnedV1237758f3(spec));
    }

    #[test]
    fn parses_and_dispatches_families_19_to_27() {
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "2378d6fc-b6ba-4a44-b951-5698ed507e4c:ability:ab2", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{2}{U}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "This creature can't be blocked this turn.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 1, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 1, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{2}{U}: This creature can't be blocked this turn.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_2378d6fc_spec(6, &p).expect("activation.catalog.pinned.v1__2378d6fc");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "activation.catalog.pinned.v1__2378d6fc", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::ActivationCatalogPinnedV12378d6fc(spec));
        let p = sample_payload(r##"{"event": "continuous", "fragment": {"kind": "enchant", "value": {"controller_relation": "any", "object_kind": "creature", "schema_version": 1}}, "handler_id": "ability.static.enchant.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_enchant_v1_spec(6, &p).expect("ability.static.enchant.v1");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "ability.static.enchant.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::AbilityStaticEnchantV1(spec));
        let p = sample_payload(r##"{"event": "activate", "handler_id": "ability.activated.self-zone-move.v1", "move": {"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": null, "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{2}{B}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Return this card from your graveyard to your hand.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 1, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{2}{B}: Return this card from your graveyard to your hand.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["graveyard"]}, "destination": "hand", "origin": "graveyard", "requires_complete_card_program": false, "schema_version": 1, "source_form": "card", "tapped": false}, "requires_complete_card_program": false, "schema_version": 1}"##);
        let spec = parse_ability_activated_self_zone_move_v1_spec(6, &p).expect("ability.activated.self-zone-move.v1");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "ability.activated.self-zone-move.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::AbilityActivatedSelfZoneMoveV1(spec));
        let p = sample_payload(r##"{"event": "cast.cost", "handler_id": "casting.additional.paid-entry-copy.v1", "paid_copy": {"instance_id": "front:n1", "keyword": "offspring", "requirements": {"B": 0, "C": 0, "G": 0, "GENERIC": 2, "R": 0, "U": 0, "W": 0}, "schema_version": 1}, "requires_complete_card_program": true, "schema_version": 1}"##);
        let spec = parse_casting_additional_paid_entry_copy_v1_spec(6, &p).expect("casting.additional.paid-entry-copy.v1");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "casting.additional.paid-entry-copy.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::CastingAdditionalPaidEntryCopyV1(spec));
        let p = sample_payload(r##"{"counter_if_shares_color_with_controlled_creature_version": 1, "op": "counter_stack_target", "stack": "$target.0"}"##);
        let spec = parse_counter_stack_target_spec(6, &p).expect("counter_stack_target");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "counter_stack_target", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::CounterStackTarget(spec));
        let p = sample_payload(r##"{"card": "$context.card", "components": "$context.event_library_components", "composition": "$context.composition", "destination": "library", "event_library_move_version": 2, "expected_zone_change_counter": "$context.card_zone_change_counter", "from": "$context.to", "op": "move_if_in_zone", "owner": "$context.owner", "position": "top", "shuffle": true}"##);
        let spec = parse_move_if_in_zone_spec(6, &p).expect("move_if_in_zone");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "move_if_in_zone", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::MoveIfInZone(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab4", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "2396299a-c031-4020-b13e-1f9bf9d64511:ability:ab4", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{3}{U}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Tap another target creature.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 3, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 3, "R": 0, "U": 1, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{3}{U}: Tap another target creature.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": false, "target_schema": {"categories": ["permanent"], "count": 1, "source_exclusion": true, "types_any": ["creature"], "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_2396299a_spec(6, &p).expect("activation.catalog.pinned.v1__2396299a");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "activation.catalog.pinned.v1__2396299a", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::ActivationCatalogPinnedV12396299a(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "choices": [{"another": false, "card_type": null, "count": 1, "kind": "sacrifice_one", "predicate": {"colors_all": [], "colors_any": [], "controller": "$actor", "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": true, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": ["creature"], "zones": ["battlefield"]}, "zone": "battlefield"}], "cost_text": "{B}, {T}, Sacrifice a creature", "effect_text": "Add {C}{C}{C}.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 1, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 3, "G": 0, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{B}, {T}, Sacrifice a creature: Add {C}{C}{C}.", "sacrifice_source": false, "tap_source": true}, "event": "activate", "handler_id": "ability.activated.mana.selected-cost.v3", "schema_version": 3}"##);
        let spec = parse_ability_activated_mana_selected_cost_v3_spec(6, &p).expect("ability.activated.mana.selected-cost.v3");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "ability.activated.mana.selected-cost.v3", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::AbilityActivatedManaSelectedCostV3(spec));
        let p = sample_payload(r##"{"event": "continuous", "fragment": {"kind": "trigger_multiplier", "value": {"predicate": "typed_source_event", "rule": "colorless_spell_or_another_permanent", "schema_version": 2, "subtype": null}}, "handler_id": "ability.static.trigger-participation.v2", "schema_version": 1}"##);
        let spec = parse_ability_static_trigger_participation_v2_spec(6, &p).expect("ability.static.trigger-participation.v2");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "ability.static.trigger-participation.v2", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::AbilityStaticTriggerParticipationV2(spec));
    }

    #[test]
    fn parses_and_dispatches_families_28_to_36() {
        let p = sample_payload(r##"{"op": "time_travel"}"##);
        let spec = parse_time_travel_spec(6, &p).expect("time_travel");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "time_travel", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::TimeTravel(spec));
        let p = sample_payload(r##"{"actor": "$controller", "count": 2, "hidden": true, "op": "choose_cards_apnap", "players": ["$target.0"], "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["hand"]}, "prompt": "Choose the required card(s) to discard.", "target": "$target.0", "then": "discard", "zone": "hand"}"##);
        let spec = parse_choose_cards_apnap_spec(6, &p).expect("choose_cards_apnap");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "choose_cards_apnap", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::ChooseCardsApnap(spec));
        let p = sample_payload(r##"{"condition": {"exclude_source": true, "predicate": {"colorless": null, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "state_predicate": null, "subtypes_all": [], "subtypes_any": ["demon", "devil", "imp", "tiefling"], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["battlefield"]}, "target_controller": "source_controller"}, "event": "characteristics.evaluate", "handler_id": "continuous.characteristics.fixed-query-grant.v1", "modifier": {"add_abilities": ["Lifelink"], "power": 1, "toughness": 1}, "schema_version": 1}"##);
        let spec = parse_continuous_characteristics_fixed_query_grant_v1_spec(6, &p).expect("continuous.characteristics.fixed-query-grant.v1");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "continuous.characteristics.fixed-query-grant.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::ContinuousCharacteristicsFixedQueryGrantV1(spec));
        let p = sample_payload(r##"{"amount": {"kind": "announced_three_counter_target_allocation", "schema_version": 1}, "cards": "$targets", "counter": "+1/+1", "maximum_targets": 3, "op": "place_counters_on_targets", "schema_version": 2, "source": "$source"}"##);
        let spec = parse_place_counters_on_targets_spec(6, &p).expect("place_counters_on_targets");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "place_counters_on_targets", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::PlaceCountersOnTargets(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [{"card_type": null, "kind": "public_query_count", "maximum": null, "minimum": 4, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": ["snow"], "tapped": null, "token": null, "types_all": [], "types_any": ["artifact", "battle", "creature", "enchantment", "land", "planeswalker"], "zones": ["battlefield"]}}], "activation_limit": null, "builtin_semantic_key": "23c881f8-37c7-4899-890e-9f6e26f9f560:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{1}, {T}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Counter target activated ability. Activate only if you control four or more snow permanents.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{1}, {T}: Counter target activated ability. Activate only if you control four or more snow permanents.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": true, "target_schema": {"categories": ["ability"], "count": 1, "predicate": "activated_ability", "source_exclusion": true, "zones": ["stack"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_23c881f8_spec(6, &p).expect("activation.catalog.pinned.v1__23c881f8");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "activation.catalog.pinned.v1__23c881f8", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::ActivationCatalogPinnedV123c881f8(spec));
        let p = sample_payload(r##"{"op": "recycle_graveyards_into_libraries", "player": "all", "recycling": {"include_hand": true, "schema_version": 2, "scope": "all_players"}}"##);
        let spec = parse_recycle_graveyards_into_libraries_spec(6, &p).expect("recycle_graveyards_into_libraries");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "recycle_graveyards_into_libraries", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::RecycleGraveyardsIntoLibraries(spec));
        let p = sample_payload(r##"{"base_power": null, "base_toughness": null, "card": "$source.zone_object", "keywords": [], "op": "apply_source_characteristics_until_end_of_turn", "power": 1, "set_card_types": null, "set_colors": null, "set_subtypes": null, "toughness": 1}"##);
        let spec = parse_apply_source_characteristics_until_end_of_turn_spec(6, &p).expect("apply_source_characteristics_until_end_of_turn");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "apply_source_characteristics_until_end_of_turn", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::ApplySourceCharacteristicsUntilEndOfTurn(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "23ea480c-99e3-4cbf-8d24-9ea92230f57b:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{T}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Prevent the next 1 damage that would be dealt to target creature and each other creature that shares a color with it this turn.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "Radiance — {T}: Prevent the next 1 damage that would be dealt to target creature and each other creature that shares a color with it this turn.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": true, "target_schema": {"categories": ["permanent"], "count": 1, "types_all": ["creature"], "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_23ea480c_spec(6, &p).expect("activation.catalog.pinned.v1__23ea480c");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "activation.catalog.pinned.v1__23ea480c", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::ActivationCatalogPinnedV123ea480c(spec));
        let p = sample_payload(r##"{"op": "set_life_total", "player": "$controller", "schema_version": 1, "value": {"kind": "permanents", "schema_version": 1}}"##);
        let spec = parse_set_life_total_spec(6, &p).expect("set_life_total");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "set_life_total", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::SetLifeTotal(spec));
    }

    #[test]
    fn parses_and_dispatches_families_37_to_45() {
        let p = sample_payload(r##"{"condition": {"damage_kind": "noncombat", "recipient": "controller"}, "event": "damage", "handler_id": "prevention.damage.noncombat_life_gain.v1", "modification": {"amount": "all", "life_gain": "prevented_amount"}, "schema_version": 1}"##);
        let spec = parse_prevention_damage_noncombat_life_gain_v1_spec(6, &p).expect("prevention.damage.noncombat_life_gain.v1");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "prevention.damage.noncombat_life_gain.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::PreventionDamageNoncombatLifeGainV1(spec));
        let p = sample_payload(r##"{"amount": {"binding_id": null, "characteristic": "mana_value", "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "committed_cast_spell_mana_value", "schema_version": 8}, "op": "damage", "source": "$source", "target": "$target.0"}"##);
        let spec = parse_damage_spec(6, &p).expect("damage");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "damage", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::Damage(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "cost_text": "{1}", "effect_text": "Add {B}.", "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 1, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{1}: Add {B}.", "sacrifice_source": false, "tap_source": false}, "event": "activate", "handler_id": "ability.activated.mana.fixed-output.v1", "schema_version": 1}"##);
        let spec = parse_ability_activated_mana_fixed_output_v1_spec(6, &p).expect("ability.activated.mana.fixed-output.v1");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "ability.activated.mana.fixed-output.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::AbilityActivatedManaFixedOutputV1(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab1", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "23f9bee4-ac7e-4828-82c0-576fee0d29b7:ability:ab1", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{T}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Target attacking creature has base power 0 until end of turn.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{T}: Target attacking creature has base power 0 until end of turn.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": true, "target_schema": {"categories": ["permanent"], "combat_state": "attacking", "count": 1, "types_any": ["creature"], "zones": ["battlefield"]}, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_23f9bee4_spec(6, &p).expect("activation.catalog.pinned.v1__23f9bee4");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "activation.catalog.pinned.v1__23f9bee4", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::ActivationCatalogPinnedV123f9bee4(spec));
        let p = sample_payload(r##"{"controller": "$controller", "count": {"binding_id": "front:front:n2:x:c6cda680468a3a5a3d9efdcd", "coefficient": 1, "kind": "public_query_effect_amount", "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "mana_colors": [], "multiplier": 1, "offset": 0, "query": null, "reduction": "object_count", "schema_version": 2, "scope": "controller_opponent_count"}, "schema_version": 2}, "op": "investigate_sequential", "schema_version": 1}"##);
        let spec = parse_investigate_sequential_spec(6, &p).expect("investigate_sequential");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "investigate_sequential", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::InvestigateSequential(spec));
        let p = sample_payload(r##"{"ability": {"ability_id": "ab3", "activation_conditions": [], "activation_limit": null, "builtin_semantic_key": "240f0835-36af-4ad8-9336-d6d3d816d293:ability:ab3", "choices": [], "color_set_mana_output": null, "complex_symbols": [], "cost_text": "{4}{W}{W}, {T}", "crew_threshold": null, "discard_source": false, "dynamic_mana_output": null, "effect_text": "Creatures you control gain flying and lifelink until end of turn.", "energy_payment": 0, "exile_source": false, "fixed_mana_outputs": [], "generic_reduction_per_legendary_creature": 0, "library_search_types": [], "life_payment": 0, "line_index": 2, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 4, "R": 0, "U": 0, "W": 2}, "mana_ability": false, "mana_spend_restriction": null, "oracle_line": "{4}{W}{W}, {T}: Creatures you control gain flying and lifelink until end of turn.", "sacrifice_source": false, "schema_version": 1, "sorcery_speed": false, "tap_source": true, "target_schema": null, "uncompiled_costs": [], "untap_source": false, "zones": ["battlefield"]}, "event": "activate", "handler_id": "activation.catalog.pinned.v1", "schema_version": 1}"##);
        let spec = parse_activation_catalog_pinned_v1_240f0835_spec(6, &p).expect("activation.catalog.pinned.v1__240f0835");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "activation.catalog.pinned.v1__240f0835", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::ActivationCatalogPinnedV1240f0835(spec));
        let p = sample_payload(r##"{"count": {"binding_id": "life:7729aa4a16b17461f20c617e", "coefficient": 1, "kind": "current_controller_life_effect_amount", "schema_version": 1}, "op": "mill", "player": "$target.0"}"##);
        let spec = parse_mill_spec(6, &p).expect("mill");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "mill", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::Mill(spec));
        let p = sample_payload(r##"{"condition": {"exclude_source": true, "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": ["dragon"], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "target_controller": "source_controller"}, "event": "characteristics.evaluate", "handler_id": "continuous.ability.fixed-query-keyword-grant.v1", "modifier": {"add_abilities": ["Haste"]}, "schema_version": 1}"##);
        let spec = parse_continuous_ability_fixed_query_keyword_grant_v1_spec(6, &p).expect("continuous.ability.fixed-query-keyword-grant.v1");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "continuous.ability.fixed-query-keyword-grant.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::ContinuousAbilityFixedQueryKeywordGrantV1(spec));
        let p = sample_payload(r##"{"op": "p2_b5_58_sahagin_trigger", "p2_b5_58_version": 1, "player": "$controller"}"##);
        let spec = parse_p2_b5_58_sahagin_trigger_spec(6, &p).expect("p2_b5_58_sahagin_trigger");
        let dispatched = dispatch_w8_bulk_2_9_24(6, "p2_b5_58_sahagin_trigger", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2924Spec::P2B558SahaginTrigger(spec));
    }

}
