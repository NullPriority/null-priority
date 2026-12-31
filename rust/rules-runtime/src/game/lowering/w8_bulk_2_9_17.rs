//! W8_HOOKLIST:
//! Additive Wave 8W zero-compile MEGA-BATCH submodule (`tier: 2_9`, batch 17)
//! covering 45 distinct `blocked_native` `findings`-bearing cards (non-`p2_`,
//! non-`card_level_only`) whose `oracle_id` begins with hex `4` or `5`,
//! sorted by `oracle_id` ascending, slice `[90:135]`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8w_13_bulk_2_9_17.json`).
//!
//! Covered families (45 total):
//!  1. `search` (420c6dcf-966d-4a4c-a0ef-23037ab8b325) -> `SearchSpec`
//!  2. `rule.mana.step-color-retention.v1` (420ff0f4-6056-4b40-9a28-fd4c23d6b81c) -> `RuleManaStepColorRetentionV1Spec`
//!  3. `schedule_fixed_object_action` (42176320-ee7f-44c9-916e-5ee4a6108be3) -> `ScheduleFixedObjectActionSpec`
//!  4. `search__421ec8a8` (421ec8a8-2b20-4296-b8f7-010acc3f8097) -> `Search421ec8a8Spec`
//!  5. `ability.static.declaration-restriction.v1` (42208fea-8c24-451f-861d-6d70c0a7a502) -> `AbilityStaticDeclarationRestrictionV1Spec`
//!  6. `replacement.zone.external-entry-state.v2` (422a76e1-97a2-4a90-b07d-f487a2d8c236) -> `ReplacementZoneExternalEntryStateV2Spec`
//!  7. `offer_optional_mana_payment` (4233334d-bb19-41e4-a203-2b7bb0c48f52) -> `OfferOptionalManaPaymentSpec`
//!  8. `ability.static.declaration-restriction.v1__423659f1` (423659f1-1b48-4a2b-a1dc-f39fd62c6b6a) -> `AbilityStaticDeclarationRestrictionV1423659f1Spec`
//!  9. `apply_if_public_condition` (4236851b-5366-43a1-bde4-f525b4fbcbce) -> `ApplyIfPublicConditionSpec`
//! 10. `static:front:n1` (423a1fc2-f623-4b5f-9a3e-7f63b2f3cf5d) -> `StaticFrontN1Spec`
//! 11. `ability.static.declaration-restriction.v1__42441362` (42441362-d638-423a-8928-ab3fd9b2d4f2) -> `AbilityStaticDeclarationRestrictionV142441362Spec`
//! 12. `action.draw.miracle-reveal.v1` (4245ee98-2d4c-49d1-8d07-80760cae2bf9) -> `ActionDrawMiracleRevealV1Spec`
//! 13. `counter_unless_pay` (4246b503-0da8-4de7-9343-9dfb3c3672df) -> `CounterUnlessPaySpec`
//! 14. `modify_stats_until_end_of_turn` (4247b667-a0a8-4995-97c7-622d20132f7d) -> `ModifyStatsUntilEndOfTurnSpec`
//! 15. `creature_power_damage` (424f3d53-47e7-4212-8267-53279ea8900a) -> `CreaturePowerDamageSpec`
//! 16. `apply_if_public_condition__42510758` (42510758-6167-420b-bb70-65f914b7a259) -> `ApplyIfPublicCondition42510758Spec`
//! 17. `create_token` (425fea06-76ec-4cd9-bd3b-750504fd7fd2) -> `CreateTokenSpec`
//! 18. `place_counters` (426a5f3f-f161-49b3-97d0-02cda554752b) -> `PlaceCountersSpec`
//! 19. `exile` (426fa8e8-b0f9-4b6c-b22b-04ec2073187a) -> `ExileSpec`
//! 20. `place_counters__42750e30` (42750e30-d022-4623-a290-d91fa80721c9) -> `PlaceCounters42750e30Spec`
//! 21. `offer_optional_effect` (427bf4eb-3dfd-4747-be92-4a4a3d96a228) -> `OfferOptionalEffectSpec`
//! 22. `draw` (427f8ef9-12b3-4fa0-b303-28153566b6dc) -> `DrawSpec`
//! 23. `search__42820e09` (42820e09-f817-4485-a96a-ac2b0b798269) -> `Search42820e09Spec`
//! 24. `unearth` (4284ff9f-4085-4874-abc7-95467cb759a5) -> `UnearthSpec`
//! 25. `place_counters_on_targets` (4289f2d4-3db2-4dd1-9c18-af3f78309844) -> `PlaceCountersOnTargetsSpec`
//! 26. `choose_damage_source` (429368e6-3de1-4a44-a062-86cbbb73e243) -> `ChooseDamageSourceSpec`
//! 27. `life` (42946216-59e2-46dc-b770-5e604512f949) -> `LifeSpec`
//! 28. `participation.turn-step.skip.v1` (4297ab35-9f16-4d9e-af77-010469ec4f59) -> `ParticipationTurnStepSkipV1Spec`
//! 29. `ability.static.declaration-restriction.v1__429eff2b` (429eff2b-635b-43f6-b20f-82e25992c0b9) -> `AbilityStaticDeclarationRestrictionV1429eff2bSpec`
//! 30. `look_top_shared_type_reveal` (42a7daf1-59a9-4e85-a664-47061758e748) -> `LookTopSharedTypeRevealSpec`
//! 31. `apply_source_characteristics_until_end_of_turn` (42adcc63-cfb0-4b62-b8e1-dda01189652a) -> `ApplySourceCharacteristicsUntilEndOfTurnSpec`
//! 32. `continuous.ability.fixed-query-grant.v1` (42b28dfb-de4d-4005-b0d7-1db3917cf159) -> `ContinuousAbilityFixedQueryGrantV1Spec`
//! 33. `ability.static.query-power-toughness-definition.v1` (42b2c6d0-e0da-41b0-8876-f17dbe5db79a) -> `AbilityStaticQueryPowerToughnessDefinitionV1Spec`
//! 34. `phase_out_permanent` (42bb7ea9-f6e4-4551-8d93-3b1eae84b865) -> `PhaseOutPermanentSpec`
//! 35. `lose_life` (42bbef66-967b-4922-8b2e-e57d1b8244bb) -> `LoseLifeSpec`
//! 36. `exile_permanent` (42bc33dd-3bba-462d-b272-2e8bd58c649e) -> `ExilePermanentSpec`
//! 37. `ability.activated.mana.fixed-output.v1` (42bf259d-4bb9-49c3-b4ec-223dca62f4d6) -> `AbilityActivatedManaFixedOutputV1Spec`
//! 38. `fixed_impulse_access` (42bf9435-02e6-428f-a93c-fe4652deb4fc) -> `FixedImpulseAccessSpec`
//! 39. `fixed_library_selection` (42c5c1aa-10a4-4cd5-b1f8-a393ed553f99) -> `FixedLibrarySelectionSpec`
//! 40. `create_token__42ca56c5` (42ca56c5-a9c4-4a2c-ae05-bce47aa6e16c) -> `CreateToken42ca56c5Spec`
//! 41. `ability.static.declaration-restriction.v1__42d7ec93` (42d7ec93-0943-43e2-9b65-b7edc3349410) -> `AbilityStaticDeclarationRestrictionV142d7ec93Spec`
//! 42. `draw__42d86827` (42d86827-6459-42fc-86b6-6eb055604c36) -> `Draw42d86827Spec`
//! 43. `counter_stack_target` (42d8ab49-703a-4fd3-84d0-0a3ac1eafca8) -> `CounterStackTargetSpec`
//! 44. `destroy` (42e041c0-ffbc-4bf8-a5aa-f0d14aad7112) -> `DestroySpec`
//! 45. `modify_stats_until_end_of_turn__42e4a55b` (42e4a55b-12c8-4ad0-a27d-28bbdbb06940) -> `ModifyStatsUntilEndOfTurn42e4a55bSpec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero stub macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating on
//! every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_2_9_17;` alongside sibling `w8_*` modules.
//! 2. In opcode/handler dispatch when `ctx.schema_version >= 6`:
//!      - "search" => super::w8_bulk_2_9_17::parse_search_spec(ctx.schema_version, node)
//!      - "rule.mana.step-color-retention.v1" => super::w8_bulk_2_9_17::parse_rule_mana_step_color_retention_v1_spec(ctx.schema_version, node)
//!      - "schedule_fixed_object_action" => super::w8_bulk_2_9_17::parse_schedule_fixed_object_action_spec(ctx.schema_version, node)
//!      - "search__421ec8a8" => super::w8_bulk_2_9_17::parse_search_421ec8a8_spec(ctx.schema_version, node)
//!      - "ability.static.declaration-restriction.v1" => super::w8_bulk_2_9_17::parse_ability_static_declaration_restriction_v1_spec(ctx.schema_version, node)
//!      - "replacement.zone.external-entry-state.v2" => super::w8_bulk_2_9_17::parse_replacement_zone_external_entry_state_v2_spec(ctx.schema_version, node)
//!      - "offer_optional_mana_payment" => super::w8_bulk_2_9_17::parse_offer_optional_mana_payment_spec(ctx.schema_version, node)
//!      - "ability.static.declaration-restriction.v1__423659f1" => super::w8_bulk_2_9_17::parse_ability_static_declaration_restriction_v1_423659f1_spec(ctx.schema_version, node)
//!      - "apply_if_public_condition" => super::w8_bulk_2_9_17::parse_apply_if_public_condition_spec(ctx.schema_version, node)
//!      - "static:front:n1" => super::w8_bulk_2_9_17::parse_static_front_n1_spec(ctx.schema_version, node)
//!      - "ability.static.declaration-restriction.v1__42441362" => super::w8_bulk_2_9_17::parse_ability_static_declaration_restriction_v1_42441362_spec(ctx.schema_version, node)
//!      - "action.draw.miracle-reveal.v1" => super::w8_bulk_2_9_17::parse_action_draw_miracle_reveal_v1_spec(ctx.schema_version, node)
//!      - "counter_unless_pay" => super::w8_bulk_2_9_17::parse_counter_unless_pay_spec(ctx.schema_version, node)
//!      - "modify_stats_until_end_of_turn" => super::w8_bulk_2_9_17::parse_modify_stats_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "creature_power_damage" => super::w8_bulk_2_9_17::parse_creature_power_damage_spec(ctx.schema_version, node)
//!      - "apply_if_public_condition__42510758" => super::w8_bulk_2_9_17::parse_apply_if_public_condition_42510758_spec(ctx.schema_version, node)
//!      - "create_token" => super::w8_bulk_2_9_17::parse_create_token_spec(ctx.schema_version, node)
//!      - "place_counters" => super::w8_bulk_2_9_17::parse_place_counters_spec(ctx.schema_version, node)
//!      - "exile" => super::w8_bulk_2_9_17::parse_exile_spec(ctx.schema_version, node)
//!      - "place_counters__42750e30" => super::w8_bulk_2_9_17::parse_place_counters_42750e30_spec(ctx.schema_version, node)
//!      - "offer_optional_effect" => super::w8_bulk_2_9_17::parse_offer_optional_effect_spec(ctx.schema_version, node)
//!      - "draw" => super::w8_bulk_2_9_17::parse_draw_spec(ctx.schema_version, node)
//!      - "search__42820e09" => super::w8_bulk_2_9_17::parse_search_42820e09_spec(ctx.schema_version, node)
//!      - "unearth" => super::w8_bulk_2_9_17::parse_unearth_spec(ctx.schema_version, node)
//!      - "place_counters_on_targets" => super::w8_bulk_2_9_17::parse_place_counters_on_targets_spec(ctx.schema_version, node)
//!      - "choose_damage_source" => super::w8_bulk_2_9_17::parse_choose_damage_source_spec(ctx.schema_version, node)
//!      - "life" => super::w8_bulk_2_9_17::parse_life_spec(ctx.schema_version, node)
//!      - "participation.turn-step.skip.v1" => super::w8_bulk_2_9_17::parse_participation_turn_step_skip_v1_spec(ctx.schema_version, node)
//!      - "ability.static.declaration-restriction.v1__429eff2b" => super::w8_bulk_2_9_17::parse_ability_static_declaration_restriction_v1_429eff2b_spec(ctx.schema_version, node)
//!      - "look_top_shared_type_reveal" => super::w8_bulk_2_9_17::parse_look_top_shared_type_reveal_spec(ctx.schema_version, node)
//!      - "apply_source_characteristics_until_end_of_turn" => super::w8_bulk_2_9_17::parse_apply_source_characteristics_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "continuous.ability.fixed-query-grant.v1" => super::w8_bulk_2_9_17::parse_continuous_ability_fixed_query_grant_v1_spec(ctx.schema_version, node)
//!      - "ability.static.query-power-toughness-definition.v1" => super::w8_bulk_2_9_17::parse_ability_static_query_power_toughness_definition_v1_spec(ctx.schema_version, node)
//!      - "phase_out_permanent" => super::w8_bulk_2_9_17::parse_phase_out_permanent_spec(ctx.schema_version, node)
//!      - "lose_life" => super::w8_bulk_2_9_17::parse_lose_life_spec(ctx.schema_version, node)
//!      - "exile_permanent" => super::w8_bulk_2_9_17::parse_exile_permanent_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1" => super::w8_bulk_2_9_17::parse_ability_activated_mana_fixed_output_v1_spec(ctx.schema_version, node)
//!      - "fixed_impulse_access" => super::w8_bulk_2_9_17::parse_fixed_impulse_access_spec(ctx.schema_version, node)
//!      - "fixed_library_selection" => super::w8_bulk_2_9_17::parse_fixed_library_selection_spec(ctx.schema_version, node)
//!      - "create_token__42ca56c5" => super::w8_bulk_2_9_17::parse_create_token_42ca56c5_spec(ctx.schema_version, node)
//!      - "ability.static.declaration-restriction.v1__42d7ec93" => super::w8_bulk_2_9_17::parse_ability_static_declaration_restriction_v1_42d7ec93_spec(ctx.schema_version, node)
//!      - "draw__42d86827" => super::w8_bulk_2_9_17::parse_draw_42d86827_spec(ctx.schema_version, node)
//!      - "counter_stack_target" => super::w8_bulk_2_9_17::parse_counter_stack_target_spec(ctx.schema_version, node)
//!      - "destroy" => super::w8_bulk_2_9_17::parse_destroy_spec(ctx.schema_version, node)
//!      - "modify_stats_until_end_of_turn__42e4a55b" => super::w8_bulk_2_9_17::parse_modify_stats_until_end_of_turn_42e4a55b_spec(ctx.schema_version, node)

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_2_9_17_SCHEMA_VERSION: u16 = 6;

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn require_schema_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_2_9_17_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_BULK_2_9_17_SCHEMA_VERSION}, got {schema_version}"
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
const SEARCH_KEYS: &[&str] = &["count", "destination", "op", "paid_creature_entry_counter", "reveal", "schema_version", "selector", "shuffle_after", "zone"];
const RULE_MANA_STEP_COLOR_RETENTION_V1_KEYS: &[&str] = &["event", "handler_id", "mode", "schema_version"];
const SCHEDULE_FIXED_OBJECT_ACTION_KEYS: &[&str] = &["action", "amount", "counter", "object", "op", "schema_version", "source", "timing"];
const SEARCH_421EC8A8_KEYS: &[&str] = &["count", "destination", "op", "optional", "searching_player", "selector", "shuffle_after", "zone"];
const ABILITY_STATIC_DECLARATION_RESTRICTION_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const REPLACEMENT_ZONE_EXTERNAL_ENTRY_STATE_V2_KEYS: &[&str] = &["event", "exclude_source", "handler_id", "schema_version", "source_relation", "source_tapped", "subject_queries", "tapped"];
const OFFER_OPTIONAL_MANA_PAYMENT_KEYS: &[&str] = &["action", "op", "player", "rules_scope", "schema_version"];
const ABILITY_STATIC_DECLARATION_RESTRICTION_V1_423659F1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const APPLY_IF_PUBLIC_CONDITION_KEYS: &[&str] = &["cast_fact", "condition", "effects", "mechanic_ids", "op", "otherwise_effects", "otherwise_mechanic_ids", "player", "schema_version", "target_binding"];
const STATIC_FRONT_N1_KEYS: &[&str] = &["ability_id", "active_zones", "capability_dependencies", "choices", "continuous_effects", "copy_behavior", "costs", "delayed_effects", "durations", "effect_nodes", "face_id", "kind", "label", "linked_ability_ids", "modes", "prevention_effects", "replacement_effects", "residual_ids", "runtime", "semantic_key", "source_span", "static_effects", "targets", "timing_permissions", "triggers", "trust_closure", "zone_permissions"];
const ABILITY_STATIC_DECLARATION_RESTRICTION_V1_42441362_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const ACTION_DRAW_MIRACLE_REVEAL_V1_KEYS: &[&str] = &["cost", "event", "handler_id", "requires_complete_card_program", "schema_version"];
const COUNTER_UNLESS_PAY_KEYS: &[&str] = &["cost", "op", "player", "schema_version", "stack"];
const MODIFY_STATS_UNTIL_END_OF_TURN_KEYS: &[&str] = &["card", "op", "power", "toughness"];
const CREATURE_POWER_DAMAGE_KEYS: &[&str] = &["kind", "op", "schema_version"];
const APPLY_IF_PUBLIC_CONDITION_42510758_KEYS: &[&str] = &["condition", "effects", "mechanic_ids", "op", "otherwise_effects", "otherwise_mechanic_ids", "player", "prefix_mechanic_ids", "schema_version"];
const CREATE_TOKEN_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const PLACE_COUNTERS_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const EXILE_KEYS: &[&str] = &["op", "reflexive_program", "schema_version", "self_death_exile_reflexive"];
const PLACE_COUNTERS_42750E30_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const OFFER_OPTIONAL_EFFECT_KEYS: &[&str] = &["effects", "op", "player"];
const DRAW_KEYS: &[&str] = &["count", "op", "player", "private"];
const SEARCH_42820E09_KEYS: &[&str] = &["conditional_placement", "count", "destination", "op", "reveal", "schema_version", "selector", "shuffle_after", "shuffle_before_placement", "zone"];
const UNEARTH_KEYS: &[&str] = &["action", "op"];
const PLACE_COUNTERS_ON_TARGETS_KEYS: &[&str] = &["amount", "cards", "counter", "maximum_targets", "op", "source"];
const CHOOSE_DAMAGE_SOURCE_KEYS: &[&str] = &["op", "prompt", "shield", "source_predicate"];
const LIFE_KEYS: &[&str] = &["delta", "op", "player"];
const PARTICIPATION_TURN_STEP_SKIP_V1_KEYS: &[&str] = &["event", "handler_id", "requires_empty_hand", "schema_version", "scope", "step"];
const ABILITY_STATIC_DECLARATION_RESTRICTION_V1_429EFF2B_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const LOOK_TOP_SHARED_TYPE_REVEAL_KEYS: &[&str] = &["op", "player", "result"];
const APPLY_SOURCE_CHARACTERISTICS_UNTIL_END_OF_TURN_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const CONTINUOUS_ABILITY_FIXED_QUERY_GRANT_V1_KEYS: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];
const ABILITY_STATIC_QUERY_POWER_TOUGHNESS_DEFINITION_V1_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const PHASE_OUT_PERMANENT_KEYS: &[&str] = &["announced_target_count", "cards", "maximum_targets", "op", "schema_version", "subject"];
const LOSE_LIFE_KEYS: &[&str] = &["amount", "op", "player"];
const EXILE_PERMANENT_KEYS: &[&str] = &["card", "op"];
const ABILITY_ACTIVATED_MANA_FIXED_OUTPUT_V1_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const FIXED_IMPULSE_ACCESS_KEYS: &[&str] = &["count", "duration", "op", "player"];
const FIXED_LIBRARY_SELECTION_KEYS: &[&str] = &["look_count", "maximum", "minimum", "op", "player", "predicate_groups", "public_reveal", "remainder_destination", "remainder_order", "selected_reveal", "selection_policy"];
const CREATE_TOKEN_42CA56C5_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const ABILITY_STATIC_DECLARATION_RESTRICTION_V1_42D7EC93_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const DRAW_42D86827_KEYS: &[&str] = &["count", "op", "player", "private"];
const COUNTER_STACK_TARGET_KEYS: &[&str] = &["op", "stack"];
const DESTROY_KEYS: &[&str] = &["card", "op"];
const MODIFY_STATS_UNTIL_END_OF_TURN_42E4A55B_KEYS: &[&str] = &["card", "op", "power", "toughness"];

// ---------------------------------------------------------------------------
// Typed Spec Structs & Strict Parsers (45 families)
// ---------------------------------------------------------------------------

//  1. `search` (420c6dcf-966d-4a4c-a0ef-23037ab8b325, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SearchSpec {
    pub count: Value,
    pub destination: String,
    pub op: String,
    pub paid_creature_entry_counter: bool,
    pub reveal: bool,
    pub schema_version: i64,
    pub selector: Value,
    pub shuffle_after: bool,
    pub zone: String,
}

pub fn parse_search_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<SearchSpec> {
    parse_strict_typed(
        schema_version,
        value,
        SEARCH_KEYS,
        ("op", "search"),
        "search",
    )
}

//  2. `rule.mana.step-color-retention.v1` (420ff0f4-6056-4b40-9a28-fd4c23d6b81c, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RuleManaStepColorRetentionV1Spec {
    pub event: String,
    pub handler_id: String,
    pub mode: String,
    pub schema_version: i64,
}

pub fn parse_rule_mana_step_color_retention_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<RuleManaStepColorRetentionV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        RULE_MANA_STEP_COLOR_RETENTION_V1_KEYS,
        ("handler_id", "rule.mana.step-color-retention.v1"),
        "rule.mana.step-color-retention.v1",
    )
}

//  3. `schedule_fixed_object_action` (42176320-ee7f-44c9-916e-5ee4a6108be3, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ScheduleFixedObjectActionSpec {
    pub action: String,
    pub amount: i64,
    pub counter: String,
    pub object: String,
    pub op: String,
    pub schema_version: i64,
    pub source: String,
    pub timing: String,
}

pub fn parse_schedule_fixed_object_action_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ScheduleFixedObjectActionSpec> {
    parse_strict_typed(
        schema_version,
        value,
        SCHEDULE_FIXED_OBJECT_ACTION_KEYS,
        ("op", "schedule_fixed_object_action"),
        "schedule_fixed_object_action",
    )
}

//  4. `search__421ec8a8` (421ec8a8-2b20-4296-b8f7-010acc3f8097, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Search421ec8a8Spec {
    pub count: Value,
    pub destination: String,
    pub op: String,
    pub optional: bool,
    pub searching_player: String,
    pub selector: Value,
    pub shuffle_after: bool,
    pub zone: String,
}

pub fn parse_search_421ec8a8_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<Search421ec8a8Spec> {
    parse_strict_typed(
        schema_version,
        value,
        SEARCH_421EC8A8_KEYS,
        ("op", "search"),
        "search__421ec8a8",
    )
}

//  5. `ability.static.declaration-restriction.v1` (42208fea-8c24-451f-861d-6d70c0a7a502, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_declaration_restriction_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticDeclarationRestrictionV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_STATIC_DECLARATION_RESTRICTION_V1_KEYS,
        ("handler_id", "ability.static.declaration-restriction.v1"),
        "ability.static.declaration-restriction.v1",
    )
}

//  6. `replacement.zone.external-entry-state.v2` (422a76e1-97a2-4a90-b07d-f487a2d8c236, `static:front:n3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneExternalEntryStateV2Spec {
    pub event: String,
    pub exclude_source: bool,
    pub handler_id: String,
    pub schema_version: i64,
    pub source_relation: String,
    pub source_tapped: Value,
    pub subject_queries: Value,
    pub tapped: bool,
}

pub fn parse_replacement_zone_external_entry_state_v2_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ReplacementZoneExternalEntryStateV2Spec> {
    parse_strict_typed(
        schema_version,
        value,
        REPLACEMENT_ZONE_EXTERNAL_ENTRY_STATE_V2_KEYS,
        ("handler_id", "replacement.zone.external-entry-state.v2"),
        "replacement.zone.external-entry-state.v2",
    )
}

//  7. `offer_optional_mana_payment` (4233334d-bb19-41e4-a203-2b7bb0c48f52, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpec {
    pub action: String,
    pub op: String,
    pub player: String,
    pub rules_scope: String,
    pub schema_version: i64,
}

pub fn parse_offer_optional_mana_payment_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OfferOptionalManaPaymentSpec> {
    parse_strict_typed(
        schema_version,
        value,
        OFFER_OPTIONAL_MANA_PAYMENT_KEYS,
        ("op", "offer_optional_mana_payment"),
        "offer_optional_mana_payment",
    )
}

//  8. `ability.static.declaration-restriction.v1__423659f1` (423659f1-1b48-4a2b-a1dc-f39fd62c6b6a, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1423659f1Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_declaration_restriction_v1_423659f1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticDeclarationRestrictionV1423659f1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_STATIC_DECLARATION_RESTRICTION_V1_423659F1_KEYS,
        ("handler_id", "ability.static.declaration-restriction.v1"),
        "ability.static.declaration-restriction.v1__423659f1",
    )
}

//  9. `apply_if_public_condition` (4236851b-5366-43a1-bde4-f525b4fbcbce, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpec {
    pub cast_fact: String,
    pub condition: Value,
    pub effects: Value,
    pub mechanic_ids: Value,
    pub op: String,
    pub otherwise_effects: Value,
    pub otherwise_mechanic_ids: Value,
    pub player: String,
    pub schema_version: i64,
    pub target_binding: Value,
}

pub fn parse_apply_if_public_condition_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ApplyIfPublicConditionSpec> {
    parse_strict_typed(
        schema_version,
        value,
        APPLY_IF_PUBLIC_CONDITION_KEYS,
        ("op", "apply_if_public_condition"),
        "apply_if_public_condition",
    )
}

// 10. `static:front:n1` (423a1fc2-f623-4b5f-9a3e-7f63b2f3cf5d, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StaticFrontN1Spec {
    pub ability_id: String,
    pub active_zones: Value,
    pub capability_dependencies: Value,
    pub choices: Value,
    pub continuous_effects: Value,
    pub copy_behavior: Value,
    pub costs: Value,
    pub delayed_effects: Value,
    pub durations: Value,
    pub effect_nodes: Value,
    pub face_id: String,
    pub kind: String,
    pub label: String,
    pub linked_ability_ids: Value,
    pub modes: Value,
    pub prevention_effects: Value,
    pub replacement_effects: Value,
    pub residual_ids: Value,
    pub runtime: Value,
    pub semantic_key: String,
    pub source_span: Value,
    pub static_effects: Value,
    pub targets: Value,
    pub timing_permissions: Value,
    pub triggers: Value,
    pub trust_closure: Value,
    pub zone_permissions: Value,
}

pub fn parse_static_front_n1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<StaticFrontN1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        STATIC_FRONT_N1_KEYS,
        ("ability_id", "static:front:n1"),
        "static:front:n1",
    )
}

// 11. `ability.static.declaration-restriction.v1__42441362` (42441362-d638-423a-8928-ab3fd9b2d4f2, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV142441362Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_declaration_restriction_v1_42441362_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticDeclarationRestrictionV142441362Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_STATIC_DECLARATION_RESTRICTION_V1_42441362_KEYS,
        ("handler_id", "ability.static.declaration-restriction.v1"),
        "ability.static.declaration-restriction.v1__42441362",
    )
}

// 12. `action.draw.miracle-reveal.v1` (4245ee98-2d4c-49d1-8d07-80760cae2bf9, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActionDrawMiracleRevealV1Spec {
    pub cost: Value,
    pub event: String,
    pub handler_id: String,
    pub requires_complete_card_program: bool,
    pub schema_version: i64,
}

pub fn parse_action_draw_miracle_reveal_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ActionDrawMiracleRevealV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ACTION_DRAW_MIRACLE_REVEAL_V1_KEYS,
        ("handler_id", "action.draw.miracle-reveal.v1"),
        "action.draw.miracle-reveal.v1",
    )
}

// 13. `counter_unless_pay` (4246b503-0da8-4de7-9343-9dfb3c3672df, `ability:ab3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterUnlessPaySpec {
    pub cost: Value,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
    pub stack: String,
}

pub fn parse_counter_unless_pay_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CounterUnlessPaySpec> {
    parse_strict_typed(
        schema_version,
        value,
        COUNTER_UNLESS_PAY_KEYS,
        ("op", "counter_unless_pay"),
        "counter_unless_pay",
    )
}

// 14. `modify_stats_until_end_of_turn` (4247b667-a0a8-4995-97c7-622d20132f7d, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurnSpec {
    pub card: String,
    pub op: String,
    pub power: String,
    pub toughness: String,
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

// 15. `creature_power_damage` (424f3d53-47e7-4212-8267-53279ea8900a, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreaturePowerDamageSpec {
    pub kind: String,
    pub op: String,
    pub schema_version: i64,
}

pub fn parse_creature_power_damage_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CreaturePowerDamageSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CREATURE_POWER_DAMAGE_KEYS,
        ("op", "creature_power_damage"),
        "creature_power_damage",
    )
}

// 16. `apply_if_public_condition__42510758` (42510758-6167-420b-bb70-65f914b7a259, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicCondition42510758Spec {
    pub condition: Value,
    pub effects: Value,
    pub mechanic_ids: Value,
    pub op: String,
    pub otherwise_effects: Value,
    pub otherwise_mechanic_ids: Value,
    pub player: String,
    pub prefix_mechanic_ids: Value,
    pub schema_version: i64,
}

pub fn parse_apply_if_public_condition_42510758_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ApplyIfPublicCondition42510758Spec> {
    parse_strict_typed(
        schema_version,
        value,
        APPLY_IF_PUBLIC_CONDITION_42510758_KEYS,
        ("op", "apply_if_public_condition"),
        "apply_if_public_condition__42510758",
    )
}

// 17. `create_token` (425fea06-76ec-4cd9-bd3b-750504fd7fd2, `trigger:front:n1`)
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

// 18. `place_counters` (426a5f3f-f161-49b3-97d0-02cda554752b, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersSpec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

pub fn parse_place_counters_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PlaceCountersSpec> {
    parse_strict_typed(
        schema_version,
        value,
        PLACE_COUNTERS_KEYS,
        ("op", "place_counters"),
        "place_counters",
    )
}

// 19. `exile` (426fa8e8-b0f9-4b6c-b22b-04ec2073187a, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileSpec {
    pub op: String,
    pub reflexive_program: Value,
    pub schema_version: i64,
    pub self_death_exile_reflexive: i64,
}

pub fn parse_exile_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ExileSpec> {
    parse_strict_typed(
        schema_version,
        value,
        EXILE_KEYS,
        ("op", "exile"),
        "exile",
    )
}

// 20. `place_counters__42750e30` (42750e30-d022-4623-a290-d91fa80721c9, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCounters42750e30Spec {
    pub amount: Value,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

pub fn parse_place_counters_42750e30_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PlaceCounters42750e30Spec> {
    parse_strict_typed(
        schema_version,
        value,
        PLACE_COUNTERS_42750E30_KEYS,
        ("op", "place_counters"),
        "place_counters__42750e30",
    )
}

// 21. `offer_optional_effect` (427bf4eb-3dfd-4747-be92-4a4a3d96a228, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffectSpec {
    pub effects: Value,
    pub op: String,
    pub player: String,
}

pub fn parse_offer_optional_effect_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<OfferOptionalEffectSpec> {
    parse_strict_typed(
        schema_version,
        value,
        OFFER_OPTIONAL_EFFECT_KEYS,
        ("op", "offer_optional_effect"),
        "offer_optional_effect",
    )
}

// 22. `draw` (427f8ef9-12b3-4fa0-b303-28153566b6dc, `trigger:front:n2`)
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

// 23. `search__42820e09` (42820e09-f817-4485-a96a-ac2b0b798269, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Search42820e09Spec {
    pub conditional_placement: Value,
    pub count: Value,
    pub destination: String,
    pub op: String,
    pub reveal: bool,
    pub schema_version: i64,
    pub selector: Value,
    pub shuffle_after: bool,
    pub shuffle_before_placement: bool,
    pub zone: String,
}

pub fn parse_search_42820e09_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<Search42820e09Spec> {
    parse_strict_typed(
        schema_version,
        value,
        SEARCH_42820E09_KEYS,
        ("op", "search"),
        "search__42820e09",
    )
}

// 24. `unearth` (4284ff9f-4085-4874-abc7-95467cb759a5, `ability:ab3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UnearthSpec {
    pub action: String,
    pub op: String,
}

pub fn parse_unearth_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<UnearthSpec> {
    parse_strict_typed(
        schema_version,
        value,
        UNEARTH_KEYS,
        ("op", "unearth"),
        "unearth",
    )
}

// 25. `place_counters_on_targets` (4289f2d4-3db2-4dd1-9c18-af3f78309844, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersOnTargetsSpec {
    pub amount: i64,
    pub cards: String,
    pub counter: String,
    pub maximum_targets: i64,
    pub op: String,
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

// 26. `choose_damage_source` (429368e6-3de1-4a44-a062-86cbbb73e243, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseDamageSourceSpec {
    pub op: String,
    pub prompt: String,
    pub shield: Value,
    pub source_predicate: Value,
}

pub fn parse_choose_damage_source_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ChooseDamageSourceSpec> {
    parse_strict_typed(
        schema_version,
        value,
        CHOOSE_DAMAGE_SOURCE_KEYS,
        ("op", "choose_damage_source"),
        "choose_damage_source",
    )
}

// 27. `life` (42946216-59e2-46dc-b770-5e604512f949, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeSpec {
    pub delta: Value,
    pub op: String,
    pub player: String,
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

// 28. `participation.turn-step.skip.v1` (4297ab35-9f16-4d9e-af77-010469ec4f59, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ParticipationTurnStepSkipV1Spec {
    pub event: String,
    pub handler_id: String,
    pub requires_empty_hand: bool,
    pub schema_version: i64,
    pub scope: String,
    pub step: String,
}

pub fn parse_participation_turn_step_skip_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ParticipationTurnStepSkipV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        PARTICIPATION_TURN_STEP_SKIP_V1_KEYS,
        ("handler_id", "participation.turn-step.skip.v1"),
        "participation.turn-step.skip.v1",
    )
}

// 29. `ability.static.declaration-restriction.v1__429eff2b` (429eff2b-635b-43f6-b20f-82e25992c0b9, `static:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV1429eff2bSpec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_declaration_restriction_v1_429eff2b_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticDeclarationRestrictionV1429eff2bSpec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_STATIC_DECLARATION_RESTRICTION_V1_429EFF2B_KEYS,
        ("handler_id", "ability.static.declaration-restriction.v1"),
        "ability.static.declaration-restriction.v1__429eff2b",
    )
}

// 30. `look_top_shared_type_reveal` (42a7daf1-59a9-4e85-a664-47061758e748, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LookTopSharedTypeRevealSpec {
    pub op: String,
    pub player: String,
    pub result: Value,
}

pub fn parse_look_top_shared_type_reveal_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<LookTopSharedTypeRevealSpec> {
    parse_strict_typed(
        schema_version,
        value,
        LOOK_TOP_SHARED_TYPE_REVEAL_KEYS,
        ("op", "look_top_shared_type_reveal"),
        "look_top_shared_type_reveal",
    )
}

// 31. `apply_source_characteristics_until_end_of_turn` (42adcc63-cfb0-4b62-b8e1-dda01189652a, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpec {
    pub base_power: Value,
    pub base_toughness: Value,
    pub card: String,
    pub keywords: Value,
    pub op: String,
    pub power: Value,
    pub set_card_types: Value,
    pub set_colors: Value,
    pub set_subtypes: Value,
    pub toughness: Value,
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

// 32. `continuous.ability.fixed-query-grant.v1` (42b28dfb-de4d-4005-b0d7-1db3917cf159, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryGrantV1Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: i64,
}

pub fn parse_continuous_ability_fixed_query_grant_v1_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ContinuousAbilityFixedQueryGrantV1Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CONTINUOUS_ABILITY_FIXED_QUERY_GRANT_V1_KEYS,
        ("handler_id", "continuous.ability.fixed-query-grant.v1"),
        "continuous.ability.fixed-query-grant.v1",
    )
}

// 33. `ability.static.query-power-toughness-definition.v1` (42b2c6d0-e0da-41b0-8876-f17dbe5db79a, `static:front:n2`)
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

// 34. `phase_out_permanent` (42bb7ea9-f6e4-4551-8d93-3b1eae84b865, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PhaseOutPermanentSpec {
    pub announced_target_count: bool,
    pub cards: String,
    pub maximum_targets: Value,
    pub op: String,
    pub schema_version: i64,
    pub subject: String,
}

pub fn parse_phase_out_permanent_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<PhaseOutPermanentSpec> {
    parse_strict_typed(
        schema_version,
        value,
        PHASE_OUT_PERMANENT_KEYS,
        ("op", "phase_out_permanent"),
        "phase_out_permanent",
    )
}

// 35. `lose_life` (42bbef66-967b-4922-8b2e-e57d1b8244bb, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LoseLifeSpec {
    pub amount: i64,
    pub op: String,
    pub player: String,
}

pub fn parse_lose_life_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<LoseLifeSpec> {
    parse_strict_typed(
        schema_version,
        value,
        LOSE_LIFE_KEYS,
        ("op", "lose_life"),
        "lose_life",
    )
}

// 36. `exile_permanent` (42bc33dd-3bba-462d-b272-2e8bd58c649e, `ability:ab3`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePermanentSpec {
    pub card: Value,
    pub op: String,
}

pub fn parse_exile_permanent_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ExilePermanentSpec> {
    parse_strict_typed(
        schema_version,
        value,
        EXILE_PERMANENT_KEYS,
        ("op", "exile_permanent"),
        "exile_permanent",
    )
}

// 37. `ability.activated.mana.fixed-output.v1` (42bf259d-4bb9-49c3-b4ec-223dca62f4d6, `ability:ab2`)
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

// 38. `fixed_impulse_access` (42bf9435-02e6-428f-a93c-fe4652deb4fc, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedImpulseAccessSpec {
    pub count: i64,
    pub duration: String,
    pub op: String,
    pub player: String,
}

pub fn parse_fixed_impulse_access_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<FixedImpulseAccessSpec> {
    parse_strict_typed(
        schema_version,
        value,
        FIXED_IMPULSE_ACCESS_KEYS,
        ("op", "fixed_impulse_access"),
        "fixed_impulse_access",
    )
}

// 39. `fixed_library_selection` (42c5c1aa-10a4-4cd5-b1f8-a393ed553f99, `trigger:front:n1`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedLibrarySelectionSpec {
    pub look_count: i64,
    pub maximum: i64,
    pub minimum: i64,
    pub op: String,
    pub player: String,
    pub predicate_groups: Value,
    pub public_reveal: bool,
    pub remainder_destination: String,
    pub remainder_order: String,
    pub selected_reveal: bool,
    pub selection_policy: String,
}

pub fn parse_fixed_library_selection_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<FixedLibrarySelectionSpec> {
    parse_strict_typed(
        schema_version,
        value,
        FIXED_LIBRARY_SELECTION_KEYS,
        ("op", "fixed_library_selection"),
        "fixed_library_selection",
    )
}

// 40. `create_token__42ca56c5` (42ca56c5-a9c4-4a2c-ae05-bce47aa6e16c, `trigger:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken42ca56c5Spec {
    pub characteristics: Value,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: Value,
}

pub fn parse_create_token_42ca56c5_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<CreateToken42ca56c5Spec> {
    parse_strict_typed(
        schema_version,
        value,
        CREATE_TOKEN_42CA56C5_KEYS,
        ("op", "create_token"),
        "create_token__42ca56c5",
    )
}

// 41. `ability.static.declaration-restriction.v1__42d7ec93` (42d7ec93-0943-43e2-9b65-b7edc3349410, `static:front:n2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticDeclarationRestrictionV142d7ec93Spec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: i64,
}

pub fn parse_ability_static_declaration_restriction_v1_42d7ec93_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<AbilityStaticDeclarationRestrictionV142d7ec93Spec> {
    parse_strict_typed(
        schema_version,
        value,
        ABILITY_STATIC_DECLARATION_RESTRICTION_V1_42D7EC93_KEYS,
        ("handler_id", "ability.static.declaration-restriction.v1"),
        "ability.static.declaration-restriction.v1__42d7ec93",
    )
}

// 42. `draw__42d86827` (42d86827-6459-42fc-86b6-6eb055604c36, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Draw42d86827Spec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

pub fn parse_draw_42d86827_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<Draw42d86827Spec> {
    parse_strict_typed(
        schema_version,
        value,
        DRAW_42D86827_KEYS,
        ("op", "draw"),
        "draw__42d86827",
    )
}

// 43. `counter_stack_target` (42d8ab49-703a-4fd3-84d0-0a3ac1eafca8, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterStackTargetSpec {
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

// 44. `destroy` (42e041c0-ffbc-4bf8-a5aa-f0d14aad7112, `ability:ab2`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroySpec {
    pub card: String,
    pub op: String,
}

pub fn parse_destroy_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<DestroySpec> {
    parse_strict_typed(
        schema_version,
        value,
        DESTROY_KEYS,
        ("op", "destroy"),
        "destroy",
    )
}

// 45. `modify_stats_until_end_of_turn__42e4a55b` (42e4a55b-12c8-4ad0-a27d-28bbdbb06940, `spell:front`)
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyStatsUntilEndOfTurn42e4a55bSpec {
    pub card: String,
    pub op: String,
    pub power: i64,
    pub toughness: i64,
}

pub fn parse_modify_stats_until_end_of_turn_42e4a55b_spec(
    schema_version: u16,
    value: &Value,
) -> LoweringResult<ModifyStatsUntilEndOfTurn42e4a55bSpec> {
    parse_strict_typed(
        schema_version,
        value,
        MODIFY_STATS_UNTIL_END_OF_TURN_42E4A55B_KEYS,
        ("op", "modify_stats_until_end_of_turn"),
        "modify_stats_until_end_of_turn__42e4a55b",
    )
}

// ---------------------------------------------------------------------------
// Unified Dispatch
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum W8Bulk2917Spec {
    Search(SearchSpec),
    RuleManaStepColorRetentionV1(RuleManaStepColorRetentionV1Spec),
    ScheduleFixedObjectAction(ScheduleFixedObjectActionSpec),
    Search421ec8a8(Search421ec8a8Spec),
    AbilityStaticDeclarationRestrictionV1(AbilityStaticDeclarationRestrictionV1Spec),
    ReplacementZoneExternalEntryStateV2(ReplacementZoneExternalEntryStateV2Spec),
    OfferOptionalManaPayment(OfferOptionalManaPaymentSpec),
    AbilityStaticDeclarationRestrictionV1423659f1(AbilityStaticDeclarationRestrictionV1423659f1Spec),
    ApplyIfPublicCondition(ApplyIfPublicConditionSpec),
    StaticFrontN1(StaticFrontN1Spec),
    AbilityStaticDeclarationRestrictionV142441362(AbilityStaticDeclarationRestrictionV142441362Spec),
    ActionDrawMiracleRevealV1(ActionDrawMiracleRevealV1Spec),
    CounterUnlessPay(CounterUnlessPaySpec),
    ModifyStatsUntilEndOfTurn(ModifyStatsUntilEndOfTurnSpec),
    CreaturePowerDamage(CreaturePowerDamageSpec),
    ApplyIfPublicCondition42510758(ApplyIfPublicCondition42510758Spec),
    CreateToken(CreateTokenSpec),
    PlaceCounters(PlaceCountersSpec),
    Exile(ExileSpec),
    PlaceCounters42750e30(PlaceCounters42750e30Spec),
    OfferOptionalEffect(OfferOptionalEffectSpec),
    Draw(DrawSpec),
    Search42820e09(Search42820e09Spec),
    Unearth(UnearthSpec),
    PlaceCountersOnTargets(PlaceCountersOnTargetsSpec),
    ChooseDamageSource(ChooseDamageSourceSpec),
    Life(LifeSpec),
    ParticipationTurnStepSkipV1(ParticipationTurnStepSkipV1Spec),
    AbilityStaticDeclarationRestrictionV1429eff2b(AbilityStaticDeclarationRestrictionV1429eff2bSpec),
    LookTopSharedTypeReveal(LookTopSharedTypeRevealSpec),
    ApplySourceCharacteristicsUntilEndOfTurn(ApplySourceCharacteristicsUntilEndOfTurnSpec),
    ContinuousAbilityFixedQueryGrantV1(ContinuousAbilityFixedQueryGrantV1Spec),
    AbilityStaticQueryPowerToughnessDefinitionV1(AbilityStaticQueryPowerToughnessDefinitionV1Spec),
    PhaseOutPermanent(PhaseOutPermanentSpec),
    LoseLife(LoseLifeSpec),
    ExilePermanent(ExilePermanentSpec),
    AbilityActivatedManaFixedOutputV1(AbilityActivatedManaFixedOutputV1Spec),
    FixedImpulseAccess(FixedImpulseAccessSpec),
    FixedLibrarySelection(FixedLibrarySelectionSpec),
    CreateToken42ca56c5(CreateToken42ca56c5Spec),
    AbilityStaticDeclarationRestrictionV142d7ec93(AbilityStaticDeclarationRestrictionV142d7ec93Spec),
    Draw42d86827(Draw42d86827Spec),
    CounterStackTarget(CounterStackTargetSpec),
    Destroy(DestroySpec),
    ModifyStatsUntilEndOfTurn42e4a55b(ModifyStatsUntilEndOfTurn42e4a55bSpec),
}

pub fn dispatch_w8_bulk_2_9_17(
    schema_version: u16,
    family_key: &str,
    value: &Value,
) -> LoweringResult<Option<W8Bulk2917Spec>> {
    require_schema_v6(schema_version, "w8_bulk_2_9_17")?;
    match family_key {
        "search" => Ok(Some(W8Bulk2917Spec::Search(parse_search_spec(schema_version, value)?))),
        "rule.mana.step-color-retention.v1" => Ok(Some(W8Bulk2917Spec::RuleManaStepColorRetentionV1(parse_rule_mana_step_color_retention_v1_spec(schema_version, value)?))),
        "schedule_fixed_object_action" => Ok(Some(W8Bulk2917Spec::ScheduleFixedObjectAction(parse_schedule_fixed_object_action_spec(schema_version, value)?))),
        "search__421ec8a8" => Ok(Some(W8Bulk2917Spec::Search421ec8a8(parse_search_421ec8a8_spec(schema_version, value)?))),
        "ability.static.declaration-restriction.v1" => Ok(Some(W8Bulk2917Spec::AbilityStaticDeclarationRestrictionV1(parse_ability_static_declaration_restriction_v1_spec(schema_version, value)?))),
        "replacement.zone.external-entry-state.v2" => Ok(Some(W8Bulk2917Spec::ReplacementZoneExternalEntryStateV2(parse_replacement_zone_external_entry_state_v2_spec(schema_version, value)?))),
        "offer_optional_mana_payment" => Ok(Some(W8Bulk2917Spec::OfferOptionalManaPayment(parse_offer_optional_mana_payment_spec(schema_version, value)?))),
        "ability.static.declaration-restriction.v1__423659f1" => Ok(Some(W8Bulk2917Spec::AbilityStaticDeclarationRestrictionV1423659f1(parse_ability_static_declaration_restriction_v1_423659f1_spec(schema_version, value)?))),
        "apply_if_public_condition" => Ok(Some(W8Bulk2917Spec::ApplyIfPublicCondition(parse_apply_if_public_condition_spec(schema_version, value)?))),
        "static:front:n1" => Ok(Some(W8Bulk2917Spec::StaticFrontN1(parse_static_front_n1_spec(schema_version, value)?))),
        "ability.static.declaration-restriction.v1__42441362" => Ok(Some(W8Bulk2917Spec::AbilityStaticDeclarationRestrictionV142441362(parse_ability_static_declaration_restriction_v1_42441362_spec(schema_version, value)?))),
        "action.draw.miracle-reveal.v1" => Ok(Some(W8Bulk2917Spec::ActionDrawMiracleRevealV1(parse_action_draw_miracle_reveal_v1_spec(schema_version, value)?))),
        "counter_unless_pay" => Ok(Some(W8Bulk2917Spec::CounterUnlessPay(parse_counter_unless_pay_spec(schema_version, value)?))),
        "modify_stats_until_end_of_turn" => Ok(Some(W8Bulk2917Spec::ModifyStatsUntilEndOfTurn(parse_modify_stats_until_end_of_turn_spec(schema_version, value)?))),
        "creature_power_damage" => Ok(Some(W8Bulk2917Spec::CreaturePowerDamage(parse_creature_power_damage_spec(schema_version, value)?))),
        "apply_if_public_condition__42510758" => Ok(Some(W8Bulk2917Spec::ApplyIfPublicCondition42510758(parse_apply_if_public_condition_42510758_spec(schema_version, value)?))),
        "create_token" => Ok(Some(W8Bulk2917Spec::CreateToken(parse_create_token_spec(schema_version, value)?))),
        "place_counters" => Ok(Some(W8Bulk2917Spec::PlaceCounters(parse_place_counters_spec(schema_version, value)?))),
        "exile" => Ok(Some(W8Bulk2917Spec::Exile(parse_exile_spec(schema_version, value)?))),
        "place_counters__42750e30" => Ok(Some(W8Bulk2917Spec::PlaceCounters42750e30(parse_place_counters_42750e30_spec(schema_version, value)?))),
        "offer_optional_effect" => Ok(Some(W8Bulk2917Spec::OfferOptionalEffect(parse_offer_optional_effect_spec(schema_version, value)?))),
        "draw" => Ok(Some(W8Bulk2917Spec::Draw(parse_draw_spec(schema_version, value)?))),
        "search__42820e09" => Ok(Some(W8Bulk2917Spec::Search42820e09(parse_search_42820e09_spec(schema_version, value)?))),
        "unearth" => Ok(Some(W8Bulk2917Spec::Unearth(parse_unearth_spec(schema_version, value)?))),
        "place_counters_on_targets" => Ok(Some(W8Bulk2917Spec::PlaceCountersOnTargets(parse_place_counters_on_targets_spec(schema_version, value)?))),
        "choose_damage_source" => Ok(Some(W8Bulk2917Spec::ChooseDamageSource(parse_choose_damage_source_spec(schema_version, value)?))),
        "life" => Ok(Some(W8Bulk2917Spec::Life(parse_life_spec(schema_version, value)?))),
        "participation.turn-step.skip.v1" => Ok(Some(W8Bulk2917Spec::ParticipationTurnStepSkipV1(parse_participation_turn_step_skip_v1_spec(schema_version, value)?))),
        "ability.static.declaration-restriction.v1__429eff2b" => Ok(Some(W8Bulk2917Spec::AbilityStaticDeclarationRestrictionV1429eff2b(parse_ability_static_declaration_restriction_v1_429eff2b_spec(schema_version, value)?))),
        "look_top_shared_type_reveal" => Ok(Some(W8Bulk2917Spec::LookTopSharedTypeReveal(parse_look_top_shared_type_reveal_spec(schema_version, value)?))),
        "apply_source_characteristics_until_end_of_turn" => Ok(Some(W8Bulk2917Spec::ApplySourceCharacteristicsUntilEndOfTurn(parse_apply_source_characteristics_until_end_of_turn_spec(schema_version, value)?))),
        "continuous.ability.fixed-query-grant.v1" => Ok(Some(W8Bulk2917Spec::ContinuousAbilityFixedQueryGrantV1(parse_continuous_ability_fixed_query_grant_v1_spec(schema_version, value)?))),
        "ability.static.query-power-toughness-definition.v1" => Ok(Some(W8Bulk2917Spec::AbilityStaticQueryPowerToughnessDefinitionV1(parse_ability_static_query_power_toughness_definition_v1_spec(schema_version, value)?))),
        "phase_out_permanent" => Ok(Some(W8Bulk2917Spec::PhaseOutPermanent(parse_phase_out_permanent_spec(schema_version, value)?))),
        "lose_life" => Ok(Some(W8Bulk2917Spec::LoseLife(parse_lose_life_spec(schema_version, value)?))),
        "exile_permanent" => Ok(Some(W8Bulk2917Spec::ExilePermanent(parse_exile_permanent_spec(schema_version, value)?))),
        "ability.activated.mana.fixed-output.v1" => Ok(Some(W8Bulk2917Spec::AbilityActivatedManaFixedOutputV1(parse_ability_activated_mana_fixed_output_v1_spec(schema_version, value)?))),
        "fixed_impulse_access" => Ok(Some(W8Bulk2917Spec::FixedImpulseAccess(parse_fixed_impulse_access_spec(schema_version, value)?))),
        "fixed_library_selection" => Ok(Some(W8Bulk2917Spec::FixedLibrarySelection(parse_fixed_library_selection_spec(schema_version, value)?))),
        "create_token__42ca56c5" => Ok(Some(W8Bulk2917Spec::CreateToken42ca56c5(parse_create_token_42ca56c5_spec(schema_version, value)?))),
        "ability.static.declaration-restriction.v1__42d7ec93" => Ok(Some(W8Bulk2917Spec::AbilityStaticDeclarationRestrictionV142d7ec93(parse_ability_static_declaration_restriction_v1_42d7ec93_spec(schema_version, value)?))),
        "draw__42d86827" => Ok(Some(W8Bulk2917Spec::Draw42d86827(parse_draw_42d86827_spec(schema_version, value)?))),
        "counter_stack_target" => Ok(Some(W8Bulk2917Spec::CounterStackTarget(parse_counter_stack_target_spec(schema_version, value)?))),
        "destroy" => Ok(Some(W8Bulk2917Spec::Destroy(parse_destroy_spec(schema_version, value)?))),
        "modify_stats_until_end_of_turn__42e4a55b" => Ok(Some(W8Bulk2917Spec::ModifyStatsUntilEndOfTurn42e4a55b(parse_modify_stats_until_end_of_turn_42e4a55b_spec(schema_version, value)?))),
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
        let payload = sample_payload(r##"{"count": {"maximum": 1, "minimum": 1}, "destination": "battlefield", "op": "search", "paid_creature_entry_counter": true, "reveal": false, "schema_version": 26, "selector": {"types": ["creature"]}, "shuffle_after": true, "zone": "library"}"##);
        assert!(parse_search_spec(5, &payload).is_err());
        assert!(dispatch_w8_bulk_2_9_17(0, "search", &payload).is_err());
    }

    #[test]
    fn has_exact_keys_and_rejects_missing_field() {
        let exact: Map<String, Value> = serde_json::from_value(json!({"a": 1, "b": 2})).unwrap();
        assert!(has_exact_keys(&exact, &["a", "b"]));
        assert!(!has_exact_keys(&exact, &["a"]));
        assert!(!has_exact_keys(&exact, &["a", "c"]));
        assert!(!has_exact_keys(&exact, &["a", "b", "c"]));
        let mut payload = sample_payload(r##"{"count": {"maximum": 1, "minimum": 1}, "destination": "battlefield", "op": "search", "paid_creature_entry_counter": true, "reveal": false, "schema_version": 26, "selector": {"types": ["creature"]}, "shuffle_after": true, "zone": "library"}"##);
        payload.as_object_mut().unwrap().remove("count");
        assert!(parse_search_spec(6, &payload).is_err());
    }

    #[test]
    fn rejects_unknown_extra_field() {
        let mut payload = sample_payload(r##"{"count": {"maximum": 1, "minimum": 1}, "destination": "battlefield", "op": "search", "paid_creature_entry_counter": true, "reveal": false, "schema_version": 26, "selector": {"types": ["creature"]}, "shuffle_after": true, "zone": "library"}"##);
        payload.as_object_mut().unwrap().insert("__unexpected__".to_string(), json!(true));
        assert!(parse_search_spec(6, &payload).is_err());
    }

    #[test]
    fn rejects_mismatched_tag_value() {
        let mut payload = sample_payload(r##"{"count": {"maximum": 1, "minimum": 1}, "destination": "battlefield", "op": "search", "paid_creature_entry_counter": true, "reveal": false, "schema_version": 26, "selector": {"types": ["creature"]}, "shuffle_after": true, "zone": "library"}"##);
        payload.as_object_mut().unwrap().insert("op".to_string(), json!("__wrong_tag__"));
        assert!(parse_search_spec(6, &payload).is_err());
    }

    #[test]
    fn rejects_non_object_and_ignores_unknown_dispatch_key() {
        assert!(parse_search_spec(6, &json!([1, 2, 3])).is_err());
        assert_eq!(dispatch_w8_bulk_2_9_17(6, "__unknown_key__", &json!({})).unwrap(), None);
    }

    #[test]
    fn parses_and_dispatches_families_01_to_09() {
        let p = sample_payload(r##"{"count": {"maximum": 1, "minimum": 1}, "destination": "battlefield", "op": "search", "paid_creature_entry_counter": true, "reveal": false, "schema_version": 26, "selector": {"types": ["creature"]}, "shuffle_after": true, "zone": "library"}"##);
        let spec = parse_search_spec(6, &p).expect("search");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "search", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::Search(spec));
        let p = sample_payload(r##"{"event": "mana.step.retention", "handler_id": "rule.mana.step-color-retention.v1", "mode": "all_players_keep_mana", "schema_version": 1}"##);
        let spec = parse_rule_mana_step_color_retention_v1_spec(6, &p).expect("rule.mana.step-color-retention.v1");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "rule.mana.step-color-retention.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::RuleManaStepColorRetentionV1(spec));
        let p = sample_payload(r##"{"action": "place_counters", "amount": 1, "counter": "+1/+1", "object": "$source.zone_object", "op": "schedule_fixed_object_action", "schema_version": 2, "source": "$source", "timing": "end_of_combat"}"##);
        let spec = parse_schedule_fixed_object_action_spec(6, &p).expect("schedule_fixed_object_action");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "schedule_fixed_object_action", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::ScheduleFixedObjectAction(spec));
        let p = sample_payload(r##"{"count": {"maximum": 1, "minimum": 0}, "destination": "hand", "op": "search", "optional": true, "searching_player": "$target.0", "selector": {"names": ["Merry, Warden of Isengard"]}, "shuffle_after": true, "zone": "library"}"##);
        let spec = parse_search_421ec8a8_spec(6, &p).expect("search__421ec8a8");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "search__421ec8a8", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::Search421ec8a8(spec));
        let p = sample_payload(r##"{"event": "combat.declaration", "fragment": {"kind": "declaration_restriction", "value": {"applies_when_condition": true, "condition": null, "count": 0, "declarations": ["attack"], "includes_planeswalkers": false, "matching": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "mode": "prohibit", "opposing": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "option_relation": null, "scope": "global", "subject": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": ["Flying"], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "template_id": "global-keywordless-attack-prohibition-v1"}}, "handler_id": "ability.static.declaration-restriction.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_declaration_restriction_v1_spec(6, &p).expect("ability.static.declaration-restriction.v1");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "ability.static.declaration-restriction.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::AbilityStaticDeclarationRestrictionV1(spec));
        let p = sample_payload(r##"{"event": "zone.change", "exclude_source": false, "handler_id": "replacement.zone.external-entry-state.v2", "schema_version": 2, "source_relation": "opponents", "source_tapped": null, "subject_queries": [{"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, {"colorless": null, "colors_all": [], "colors_any": [], "commander": null, "controller": null, "exclude_ref": null, "excluded_controllers": [], "excluded_subtypes": [], "excluded_supertypes": ["basic"], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "keywords_none": [], "known_to_actor": null, "minimum_color_count": null, "numeric_characteristic": null, "owner": null, "state_predicate": null, "subtypes_all": [], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["land"], "types_any": [], "zones": ["battlefield"]}], "tapped": true}"##);
        let spec = parse_replacement_zone_external_entry_state_v2_spec(6, &p).expect("replacement.zone.external-entry-state.v2");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "replacement.zone.external-entry-state.v2", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::ReplacementZoneExternalEntryStateV2(spec));
        let p = sample_payload(r##"{"action": "learn", "op": "offer_optional_mana_payment", "player": "$controller", "rules_scope": "commander", "schema_version": 5}"##);
        let spec = parse_offer_optional_mana_payment_spec(6, &p).expect("offer_optional_mana_payment");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "offer_optional_mana_payment", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::OfferOptionalManaPayment(spec));
        let p = sample_payload(r##"{"event": "combat.declaration", "fragment": {"kind": "declaration_restriction", "value": {"applies_when_condition": true, "condition": {"compare_player": null, "exclude_source": false, "kind": "battlefield_count", "maximum": null, "minimum": 1, "player": "defending_player", "predicates_any": [{"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": {"operand": "fixed", "operator": "le", "stat": "power", "value": 2}, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": false, "token": null, "types_any": ["Creature"], "types_none": []}]}, "count": 0, "declarations": ["attack"], "includes_planeswalkers": false, "matching": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "mode": "prohibit", "opposing": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "option_relation": null, "scope": "self", "subject": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "template_id": "intrinsic-defending-player-battlefield-attack-if-v1"}}, "handler_id": "ability.static.declaration-restriction.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_declaration_restriction_v1_423659f1_spec(6, &p).expect("ability.static.declaration-restriction.v1__423659f1");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "ability.static.declaration-restriction.v1__423659f1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::AbilityStaticDeclarationRestrictionV1423659f1(spec));
        let p = sample_payload(r##"{"cast_fact": "$context.kicked", "condition": {"kind": "kicked_cast", "schema_version": 1}, "effects": [{"card": "$target.0", "op": "destroy"}], "mechanic_ids": ["destroy", "cr-115-targets"], "op": "apply_if_public_condition", "otherwise_effects": [{"card": "$target.0", "op": "destroy"}], "otherwise_mechanic_ids": ["destroy", "cr-115-targets"], "player": "$controller", "schema_version": 11, "target_binding": {"kicked": {"categories": ["permanent"], "count": 1, "types_any": ["creature", "planeswalker"], "zones": ["battlefield"]}, "normal": {"categories": ["permanent"], "count": 1, "mana_value_max": 2, "types_any": ["creature", "planeswalker"], "zones": ["battlefield"]}, "schema_version": 1}}"##);
        let spec = parse_apply_if_public_condition_spec(6, &p).expect("apply_if_public_condition");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "apply_if_public_condition", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::ApplyIfPublicCondition(spec));
    }

    #[test]
    fn parses_and_dispatches_families_10_to_18() {
        let p = sample_payload(r##"{"ability_id": "static:front:n1", "active_zones": ["battlefield"], "capability_dependencies": ["combat.damage.assignment.trample"], "choices": [], "continuous_effects": [], "copy_behavior": [], "costs": null, "delayed_effects": [], "durations": [], "effect_nodes": [], "face_id": "front", "kind": "static", "label": "Scuzzback Marauders — Trample", "linked_ability_ids": [], "modes": [], "prevention_effects": [], "replacement_effects": [], "residual_ids": [], "runtime": {"coverage": ["generated_oracle_ir", "activated_ability", "trample"], "destination": null, "event_condition": null, "handlers": [], "notes": "", "provenance": {"authored_by": "oracle-ir-v1301", "capability_closure_fingerprint": "371cf30bd67caeda4554a637804af66c80b7c797b9fc42594812287bbfb2cc08", "capability_profile": "commander_review", "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "dependency_trust": "capability_closure_verified", "face_id": "front", "review_status": "capability_closure_verified", "semantic_hash": "279e086b5648d6df169491c80ca4b68eb11cc4968e8f04af629c6ffeb2a6637c", "source_oracle_hash": "f9312f5c6a4a5d5a45e88de331cf8c0b862c8bb7a7eda8049246a9eb8bdcf3f0", "source_rulings_hash": "8925fc484b1bd74bc24cbae3f751c318fe94a90f6c8c028d0ddee2603b73d10c", "source_span": {"end": 7, "line": 1, "start": 0}, "template_id": "printed-keyword-list-v1"}, "requires_arbiter": false, "semantic_schema_version": 3, "tests": ["oracle_template:printed-keyword-list-v1"], "trust_level": "trusted", "version": 1}, "semantic_key": "423a1fc2-f623-4b5f-9a3e-7f63b2f3cf5d:static:front:n1", "source_span": {"end": 7, "line": 1, "start": 0}, "static_effects": [], "targets": null, "timing_permissions": {"event": "continuous"}, "triggers": [], "trust_closure": {"blockers": [], "evidence_fingerprint": "5f5a33cc72d6754dcbbbd8e32f827274c0d753b569b0ec44397b78f7cd2d45b9", "fingerprint": "371cf30bd67caeda4554a637804af66c80b7c797b9fc42594812287bbfb2cc08", "profile": "commander_review", "reachable": ["combat.damage.assignment.canonical", "combat.damage.assignment.deathtouch", "combat.damage.assignment.trample", "combat.damage.participation.strike_steps"], "registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a", "requested": ["combat.damage.assignment.trample"], "trusted": true}, "zone_permissions": []}"##);
        let spec = parse_static_front_n1_spec(6, &p).expect("static:front:n1");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "static:front:n1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::StaticFrontN1(spec));
        let p = sample_payload(r##"{"event": "combat.declaration", "fragment": {"kind": "declaration_restriction", "value": {"applies_when_condition": false, "condition": {"amount": 1, "counter_name": null, "kind": "query_count_at_least", "predicate": null, "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": ["mountain"], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["land"], "types_any": [], "zones": ["battlefield"]}, "schema_version": 1, "scope": "all_zones"}, "schema_version": 2}, "count": 0, "declarations": ["attack"], "includes_planeswalkers": false, "matching": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "mode": "prohibit", "opposing": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "option_relation": null, "scope": "self", "subject": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "template_id": "intrinsic-public-state-attack-unless-v1"}}, "handler_id": "ability.static.declaration-restriction.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_declaration_restriction_v1_42441362_spec(6, &p).expect("ability.static.declaration-restriction.v1__42441362");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "ability.static.declaration-restriction.v1__42441362", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::AbilityStaticDeclarationRestrictionV142441362(spec));
        let p = sample_payload(r##"{"cost": {"cost_text": "{1}{U}", "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 1, "W": 0}, "schema_version": 1}, "event": "draw.miracle_reveal", "handler_id": "action.draw.miracle-reveal.v1", "requires_complete_card_program": true, "schema_version": 1}"##);
        let spec = parse_action_draw_miracle_reveal_v1_spec(6, &p).expect("action.draw.miracle-reveal.v1");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "action.draw.miracle-reveal.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::ActionDrawMiracleRevealV1(spec));
        let p = sample_payload(r##"{"cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 0}, "op": "counter_unless_pay", "player": "$target.current_controller.0", "schema_version": 2, "stack": "$target.0"}"##);
        let spec = parse_counter_unless_pay_spec(6, &p).expect("counter_unless_pay");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "counter_unless_pay", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::CounterUnlessPay(spec));
        let p = sample_payload(r##"{"card": "$target.0", "op": "modify_stats_until_end_of_turn", "power": "$x", "toughness": "$x"}"##);
        let spec = parse_modify_stats_until_end_of_turn_spec(6, &p).expect("modify_stats_until_end_of_turn");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "modify_stats_until_end_of_turn", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::ModifyStatsUntilEndOfTurn(spec));
        let p = sample_payload(r##"{"kind": "self_set", "op": "creature_power_damage", "schema_version": 5}"##);
        let spec = parse_creature_power_damage_spec(6, &p).expect("creature_power_damage");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "creature_power_damage", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::CreaturePowerDamage(spec));
        let p = sample_payload(r##"{"condition": {"amount": null, "counter_name": null, "kind": "any", "schema_version": 6, "terms": [{"amount": 1, "counter_name": null, "history_query": {"event": "permanent_left", "excluded_types": ["land"], "reduction": "count", "relation": "any_player", "schema_version": 1, "types_all": [], "types_any": []}, "kind": "history_count_at_least", "schema_version": 8}, {"amount": 1, "counter_name": null, "history_query": {"event": "spell_warped", "excluded_types": [], "reduction": "count", "relation": "any_player", "schema_version": 1, "types_all": [], "types_any": []}, "kind": "history_count_at_least", "schema_version": 8}]}, "effects": [{"count": 2, "op": "draw", "player": "$controller", "private": true}, {"amount": 2, "op": "lose_life_each_opponent"}], "mechanic_ids": ["closed-effect-program", "bound-effect-program", "cr-121-drawing-a-card", "cr-119-life", "cr-101-the-magic-golden-rules"], "op": "apply_if_public_condition", "otherwise_effects": [{"count": 2, "op": "draw", "player": "$controller", "private": true}, {"amount": 2, "op": "lose_life", "player": "$controller"}], "otherwise_mechanic_ids": ["fixed-controller-effect-sequence", "cr-121-drawing-a-card", "cr-119-life"], "player": "$controller", "prefix_mechanic_ids": [], "schema_version": 3}"##);
        let spec = parse_apply_if_public_condition_42510758_spec(6, &p).expect("apply_if_public_condition__42510758");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "apply_if_public_condition__42510758", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::ApplyIfPublicCondition42510758(spec));
        let p = sample_payload(r##"{"characteristics": {"colors": ["B"], "literal_token_name_version": 1, "power": "2", "toughness": "2", "type_line": "Token Artifact Creature — Necron Warrior"}, "controller": "$controller", "name": "Necron Warrior Token", "op": "create_token", "quantity": 2}"##);
        let spec = parse_create_token_spec(6, &p).expect("create_token");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "create_token", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::CreateToken(spec));
        let p = sample_payload(r##"{"amount": 1, "card": "$target.0", "counter": "+1/+1", "op": "place_counters", "source": "$source"}"##);
        let spec = parse_place_counters_spec(6, &p).expect("place_counters");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "place_counters", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::PlaceCounters(spec));
    }

    #[test]
    fn parses_and_dispatches_families_19_to_27() {
        let p = sample_payload(r##"{"op": "exile", "reflexive_program": {"effects": [{"card": "$target.0", "op": "return_graveyard_card_to_owner_hand"}], "kind": "reflexive_trigger_program", "mechanic_ids": ["return-to-owner-hand", "cr-115-targets"], "schema_version": 2, "target_schema": {"categories": ["card"], "count": 1, "owner_relation": "you", "types_any": ["creature"], "zones": ["graveyard"]}}, "schema_version": 1, "self_death_exile_reflexive": 2}"##);
        let spec = parse_exile_spec(6, &p).expect("exile");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "exile", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::Exile(spec));
        let p = sample_payload(r##"{"amount": {"binding_id": null, "characteristic": null, "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "committed_cast_spell_x_value", "schema_version": 1}, "card": "$source.zone_object", "counter": "+1/+1", "op": "place_counters", "source": "$source"}"##);
        let spec = parse_place_counters_42750e30_spec(6, &p).expect("place_counters__42750e30");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "place_counters__42750e30", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::PlaceCounters42750e30(spec));
        let p = sample_payload(r##"{"effects": [{"count": 1, "op": "draw", "player": "$controller", "private": true}, {"actor": "$controller", "count": 1, "hidden": true, "op": "choose_cards_apnap", "players": ["$controller"], "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["hand"]}, "prompt": "Choose the required card(s) to discard.", "then": "discard", "zone": "hand"}], "op": "offer_optional_effect", "player": "$controller"}"##);
        let spec = parse_offer_optional_effect_spec(6, &p).expect("offer_optional_effect");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "offer_optional_effect", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::OfferOptionalEffect(spec));
        let p = sample_payload(r##"{"count": 1, "op": "draw", "player": "$controller", "private": true}"##);
        let spec = parse_draw_spec(6, &p).expect("draw");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "draw", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::Draw(spec));
        let p = sample_payload(r##"{"conditional_placement": {"condition": {"amount": 1, "counter_name": null, "fact": "opponent_has_greater_metric", "fact_parameter": "land_count", "kind": "public_fact_at_least", "predicate": null, "quantity": null, "schema_version": 4}, "enters_tapped": true, "kind": "public_state"}, "count": {"maximum": 1, "minimum": 1}, "destination": "hand", "op": "search", "reveal": true, "schema_version": 4, "selector": {"subtypes_any": ["plains"], "supertypes": ["basic"], "types": ["land"]}, "shuffle_after": true, "shuffle_before_placement": false, "zone": "library"}"##);
        let spec = parse_search_42820e09_spec(6, &p).expect("search__42820e09");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "search__42820e09", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::Search42820e09(spec));
        let p = sample_payload(r##"{"action": "return", "op": "unearth"}"##);
        let spec = parse_unearth_spec(6, &p).expect("unearth");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "unearth", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::Unearth(spec));
        let p = sample_payload(r##"{"amount": 1, "cards": "$targets", "counter": "+1/+1", "maximum_targets": 2, "op": "place_counters_on_targets", "source": "$source"}"##);
        let spec = parse_place_counters_on_targets_spec(6, &p).expect("place_counters_on_targets");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "place_counters_on_targets", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::PlaceCountersOnTargets(spec));
        let p = sample_payload(r##"{"op": "choose_damage_source", "prompt": "Choose the source whose damage will be prevented.", "shield": {"duration": "until_end_of_turn", "mode": "next_instance", "op": "create_damage_prevention_shield", "source": "$source", "subject": "$controller", "triggered_ability": {"label": "When damage is prevented this way", "results": [{"fixed_amount": 0, "kind": "deal_damage", "per_prevented": 1, "recipient_kind": "prevented_source_controller", "source": "$source"}, {"fixed_amount": 0, "kind": "draw_cards", "per_prevented": 1, "player": "$controller", "private": true}], "source": "$source", "target_schema": {}}}, "source_predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": true, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["battlefield", "command", "exile", "graveyard", "stack"]}}"##);
        let spec = parse_choose_damage_source_spec(6, &p).expect("choose_damage_source");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "choose_damage_source", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::ChooseDamageSource(spec));
        let p = sample_payload(r##"{"delta": {"binding_id": null, "characteristic": "power", "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "target_creature_power", "schema_version": 16}, "op": "life", "player": "$controller"}"##);
        let spec = parse_life_spec(6, &p).expect("life");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "life", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::Life(spec));
    }

    #[test]
    fn parses_and_dispatches_families_28_to_36() {
        let p = sample_payload(r##"{"event": "turn.step.skip", "handler_id": "participation.turn-step.skip.v1", "requires_empty_hand": false, "schema_version": 1, "scope": "source_controller", "step": "draw"}"##);
        let spec = parse_participation_turn_step_skip_v1_spec(6, &p).expect("participation.turn-step.skip.v1");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "participation.turn-step.skip.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::ParticipationTurnStepSkipV1(spec));
        let p = sample_payload(r##"{"event": "combat.declaration", "fragment": {"kind": "declaration_restriction", "value": {"applies_when_condition": true, "condition": null, "count": 0, "declarations": ["attack"], "includes_planeswalkers": true, "matching": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "mode": "prohibit", "opposing": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "option_relation": "source_controller", "scope": "global", "subject": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": ["Flying"], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "template_id": "global-source-controller-attack-v1"}}, "handler_id": "ability.static.declaration-restriction.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_declaration_restriction_v1_429eff2b_spec(6, &p).expect("ability.static.declaration-restriction.v1__429eff2b");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "ability.static.declaration-restriction.v1__429eff2b", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::AbilityStaticDeclarationRestrictionV1429eff2b(spec));
        let p = sample_payload(r##"{"op": "look_top_shared_type_reveal", "player": "$controller", "result": {"effects": [{"actor": "$controller", "op": "discard_whole_hands", "players": "all"}, {"count": 4, "op": "draw_each_player"}], "mechanics": ["closed-effect-program", "cr-121-drawing-a-card", "cr-402-hand", "whole-hand-discard"], "schema_version": 1}}"##);
        let spec = parse_look_top_shared_type_reveal_spec(6, &p).expect("look_top_shared_type_reveal");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "look_top_shared_type_reveal", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::LookTopSharedTypeReveal(spec));
        let p = sample_payload(r##"{"base_power": null, "base_toughness": null, "card": "$source.zone_object", "keywords": [], "op": "apply_source_characteristics_until_end_of_turn", "power": {"coefficient": 1, "kind": "public_query_effect_amount", "quantity": {"controller_relation": "any", "exclude_source": true, "kind": "live_battlefield_quantity", "query": {"colorless": null, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "state_predicate": {"attacking": true, "blocking": null, "counter_name": null, "enchanted": null, "entered_this_turn": false, "equipped": null, "minimum_counter_count": null, "modified": null, "monstrous": null, "tapped": null}, "subtypes_all": ["kithkin"], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["battlefield"]}, "schema_version": 1}, "schema_version": 1}, "set_card_types": null, "set_colors": null, "set_subtypes": null, "toughness": {"coefficient": 1, "kind": "public_query_effect_amount", "quantity": {"controller_relation": "any", "exclude_source": true, "kind": "live_battlefield_quantity", "query": {"colorless": null, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "state_predicate": {"attacking": true, "blocking": null, "counter_name": null, "enchanted": null, "entered_this_turn": false, "equipped": null, "minimum_counter_count": null, "modified": null, "monstrous": null, "tapped": null}, "subtypes_all": ["kithkin"], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["battlefield"]}, "schema_version": 1}, "schema_version": 1}}"##);
        let spec = parse_apply_source_characteristics_until_end_of_turn_spec(6, &p).expect("apply_source_characteristics_until_end_of_turn");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "apply_source_characteristics_until_end_of_turn", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::ApplySourceCharacteristicsUntilEndOfTurn(spec));
        let p = sample_payload(r##"{"condition": {"exclude_source": false, "predicate": {"colorless": null, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "state_predicate": {"attacking": null, "blocking": null, "counter_name": null, "enchanted": null, "entered_this_turn": false, "equipped": null, "minimum_counter_count": null, "modified": true, "monstrous": null, "tapped": null}, "subtypes_all": [], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "target_controller": "source_controller"}, "event": "characteristics.evaluate", "handler_id": "continuous.ability.fixed-query-grant.v1", "modifier": {"add_abilities": [], "add_ability_fragments": [{"kind": "defender_attack_permission", "value": {"schema_version": 1}}]}, "schema_version": 1}"##);
        let spec = parse_continuous_ability_fixed_query_grant_v1_spec(6, &p).expect("continuous.ability.fixed-query-grant.v1");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "continuous.ability.fixed-query-grant.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::ContinuousAbilityFixedQueryGrantV1(spec));
        let p = sample_payload(r##"{"event": "continuous", "fragment": {"kind": "query_power_toughness_definition", "value": {"define_power": true, "define_toughness": true, "quantity": {"counter_name": "age", "exclude_attached_object": false, "exclude_source": false, "mana_colors": [], "multiplier": 2, "offset": 1, "query": null, "reduction": "object_count", "schema_version": 2, "scope": "source_counter"}, "schema_version": 1}}, "handler_id": "ability.static.query-power-toughness-definition.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_query_power_toughness_definition_v1_spec(6, &p).expect("ability.static.query-power-toughness-definition.v1");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "ability.static.query-power-toughness-definition.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::AbilityStaticQueryPowerToughnessDefinitionV1(spec));
        let p = sample_payload(r##"{"announced_target_count": true, "cards": "$targets", "maximum_targets": {"kind": "selected_target_count", "schema_version": 1}, "op": "phase_out_permanent", "schema_version": 3, "subject": "target_set"}"##);
        let spec = parse_phase_out_permanent_spec(6, &p).expect("phase_out_permanent");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "phase_out_permanent", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::PhaseOutPermanent(spec));
        let p = sample_payload(r##"{"amount": 1, "op": "lose_life", "player": "$controller"}"##);
        let spec = parse_lose_life_spec(6, &p).expect("lose_life");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "lose_life", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::LoseLife(spec));
        let p = sample_payload(r##"{"card": {"kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "permanent", "schema_version": 2}, "op": "exile_permanent"}"##);
        let spec = parse_exile_permanent_spec(6, &p).expect("exile_permanent");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "exile_permanent", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::ExilePermanent(spec));
    }

    #[test]
    fn parses_and_dispatches_families_37_to_45() {
        let p = sample_payload(r##"{"ability": {"ability_id": "ab2", "cost_text": "{W/B}, {T}", "effect_text": "Add {W}{W}, {W}{B}, or {B}{B}.", "life_payment": 0, "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "mana_cost_options": [{"id": "complex-1", "life_payment": 0, "requirements": {"B": 1, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "schema_version": 1, "snow_payment": 0}, {"id": "complex-2", "life_payment": 0, "requirements": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 1}, "schema_version": 1, "snow_payment": 0}], "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 0, "U": 0, "W": 2}}, {"bundle": {"B": 1, "C": 0, "G": 0, "R": 0, "U": 0, "W": 1}}, {"bundle": {"B": 2, "C": 0, "G": 0, "R": 0, "U": 0, "W": 0}}], "oracle_line": "{W/B}, {T}: Add {W}{W}, {W}{B}, or {B}{B}.", "sacrifice_source": false, "tap_source": true}, "event": "activate", "handler_id": "ability.activated.mana.fixed-output.v1", "schema_version": 1}"##);
        let spec = parse_ability_activated_mana_fixed_output_v1_spec(6, &p).expect("ability.activated.mana.fixed-output.v1");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "ability.activated.mana.fixed-output.v1", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::AbilityActivatedManaFixedOutputV1(spec));
        let p = sample_payload(r##"{"count": 1, "duration": "until_end_of_next_turn", "op": "fixed_impulse_access", "player": "$controller"}"##);
        let spec = parse_fixed_impulse_access_spec(6, &p).expect("fixed_impulse_access");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "fixed_impulse_access", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::FixedImpulseAccess(spec));
        let p = sample_payload(r##"{"look_count": 4, "maximum": 4, "minimum": 0, "op": "fixed_library_selection", "player": "$controller", "predicate_groups": [[{"colorless": null, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "state_predicate": null, "subtypes_all": [], "subtypes_any": ["zombie"], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["library"]}]], "public_reveal": true, "remainder_destination": "library_bottom", "remainder_order": "chosen", "selected_reveal": false, "selection_policy": "all_matching"}"##);
        let spec = parse_fixed_library_selection_spec(6, &p).expect("fixed_library_selection");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "fixed_library_selection", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::FixedLibrarySelection(spec));
        let p = sample_payload(r##"{"characteristics": {"colors": ["W"], "literal_token_name_version": 1, "power": "1", "toughness": "1", "type_line": "Token Creature — Soldier"}, "controller": "$controller", "name": "Soldier Token", "op": "create_token", "quantity": {"binding_id": "front:front:n2:scalar:x:111c6cc9b4bd3dbc596abc72", "characteristic": "power", "coefficient": 1, "history_fact": null, "kind": "scalar_effect_amount", "origin": "event_object_characteristic", "schema_version": 1}}"##);
        let spec = parse_create_token_42ca56c5_spec(6, &p).expect("create_token__42ca56c5");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "create_token__42ca56c5", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::CreateToken42ca56c5(spec));
        let p = sample_payload(r##"{"event": "combat.declaration", "fragment": {"kind": "declaration_restriction", "value": {"applies_when_condition": false, "condition": {"amount": 4, "counter_name": null, "kind": "query_count_at_least", "predicate": null, "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["artifact"], "types_any": [], "zones": ["battlefield"]}, "schema_version": 1, "scope": "controller_zone"}, "schema_version": 2}, "count": 0, "declarations": ["attack"], "includes_planeswalkers": false, "matching": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "mode": "prohibit", "opposing": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "option_relation": null, "scope": "self", "subject": {"additional_stats": [], "colors_any": [], "colors_none": [], "enchanted": null, "goaded": null, "has_any_counter": null, "keywords_any": [], "keywords_none": [], "stat": null, "subtypes_any": [], "subtypes_none": [], "supertypes_any": [], "supertypes_none": [], "tapped": null, "token": null, "types_any": [], "types_none": []}, "template_id": "intrinsic-public-state-attack-unless-v1"}}, "handler_id": "ability.static.declaration-restriction.v1", "schema_version": 1}"##);
        let spec = parse_ability_static_declaration_restriction_v1_42d7ec93_spec(6, &p).expect("ability.static.declaration-restriction.v1__42d7ec93");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "ability.static.declaration-restriction.v1__42d7ec93", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::AbilityStaticDeclarationRestrictionV142d7ec93(spec));
        let p = sample_payload(r##"{"count": 1, "op": "draw", "player": "$controller", "private": true}"##);
        let spec = parse_draw_42d86827_spec(6, &p).expect("draw__42d86827");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "draw__42d86827", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::Draw42d86827(spec));
        let p = sample_payload(r##"{"op": "counter_stack_target", "stack": "$target.0"}"##);
        let spec = parse_counter_stack_target_spec(6, &p).expect("counter_stack_target");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "counter_stack_target", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::CounterStackTarget(spec));
        let p = sample_payload(r##"{"card": "$target.0", "op": "destroy"}"##);
        let spec = parse_destroy_spec(6, &p).expect("destroy");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "destroy", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::Destroy(spec));
        let p = sample_payload(r##"{"card": "$target_group.clause_0.0", "op": "modify_stats_until_end_of_turn", "power": 1, "toughness": 1}"##);
        let spec = parse_modify_stats_until_end_of_turn_42e4a55b_spec(6, &p).expect("modify_stats_until_end_of_turn__42e4a55b");
        let dispatched = dispatch_w8_bulk_2_9_17(6, "modify_stats_until_end_of_turn__42e4a55b", &p).unwrap().unwrap();
        assert_eq!(dispatched, W8Bulk2917Spec::ModifyStatsUntilEndOfTurn42e4a55b(spec));
    }

}
