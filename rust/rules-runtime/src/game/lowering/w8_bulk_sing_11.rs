//! W8_HOOKLIST:
//! Additive Wave 8U MEGA-BATCH zero-compile submodule covering 45 distinct
//! uncovered `blocked_native` `singleton` (non-`p2_`) cards mined from
//! `np_project_v6_wave7_final/results.jsonl` (`oracle_id` prefix `4`/`5`,
//! sorted ascending, slice `[45:90]`, skipped opcodes/handlers already in
//! sibling `w8_*.rs`), joined against `corpus_enriched_jsonl` (45/45 matched;
//! see `w8_reports/w8u_03_bulk_sing_11.json`).
//!
//! Covered singleton specs (45 distinct handler_ids, 45 unique cards):
//!  1. `exile_permanent` (oracle `4137a22c...`) -> `ExilePermanentSpec`
//!  2. `attach` (oracle `414f1c42...`) -> `AttachSpec`
//!  3. `contains_any` (oracle `41dd7ec7...`) -> `ContainsAnySpec`
//!  4. `rule.mana.step-color-retention.v1` (oracle `420ff0f4...`) -> `RuleManaStepColorRetentionV1Spec`
//!  5. `continuous.ability.fixed-query-grant.v1` (oracle `42b28dfb...`) -> `ContinuousAbilityFixedQueryGrantV1Spec`
//!  6. `regenerate` (oracle `42c5c1aa...`) -> `RegenerateSpec`
//!  7. `exile_fixed_library_tops_and_cast` (oracle `43306a78...`) -> `ExileFixedLibraryTopsAndCastSpec`
//!  8. `modification.cast-cost.fixed-query.v1` (oracle `43f2969e...`) -> `ModificationCastCostFixedQueryV1Spec`
//!  9. `casting.lifecycle.fixed-public.v1` (oracle `43febbcd...`) -> `CastingLifecycleFixedPublicV1Spec`
//! 10. `set_colors` (oracle `44154004...`) -> `SetColorsSpec`
//! 11. `reveal_until_library_selection` (oracle `446db5a4...`) -> `RevealUntilLibrarySelectionSpec`
//! 12. `count_gte` (oracle `4489a526...`) -> `CountGteSpec`
//! 13. `ability.activated.mana.hand-exile-source.v6` (oracle `44e0ffa3...`) -> `AbilityActivatedManaHandExileSourceV6Spec`
//! 14. `falsy` (oracle `457cf958...`) -> `FalsySpec`
//! 15. `modify_all_matching_permanents_until_end_of_turn` (oracle `4636afb5...`) -> `ModifyAllMatchingPermanentsUntilEndOfTurnSpec`
//! 16. `tap_targets` (oracle `4640ce0e...`) -> `TapTargetsSpec`
//! 17. `damage_each_opponent` (oracle `464df46a...`) -> `DamageEachOpponentSpec`
//! 18. `replacement.life.loss.multiplier.opponent_own_turn.v1` (oracle `469956a2...`) -> `ReplacementLifeLossMultiplierOpponentOwnTuSpec`
//! 19. `replacement.draw.controller_library_random_bottom.v2` (oracle `473aba5a...`) -> `ReplacementDrawControllerLibraryRandomBottoSpec`
//! 20. `connive` (oracle `47654b36...`) -> `ConniveSpec`
//! 21. `continuous.anthem.fixed-query.v2` (oracle `4789ac35...`) -> `ContinuousAnthemFixedQueryV2Spec`
//! 22. `ability.static.query-power-toughness-definition.v1` (oracle `478eeed5...`) -> `AbilityStaticQueryPowerToughnessDefinitionSpec`
//! 23. `opponent-must-attack-any-defender-v1` (oracle `47af21d3...`) -> `OpponentMustAttackAnyDefenderV1Spec`
//! 24. `exile` (oracle `48712d36...`) -> `ExileSpec`
//! 25. `time_travel` (oracle `48f80047...`) -> `TimeTravelSpec`
//! 26. `replacement.zone.dynamic-self-entry-counter.v1` (oracle `48fa47c0...`) -> `ReplacementZoneDynamicSelfEntryCounterV1Spec`
//! 27. `exile_public_graveyard_targets` (oracle `493acba2...`) -> `ExilePublicGraveyardTargetsSpec`
//! 28. `exile_top_library_card` (oracle `4a6b254e...`) -> `ExileTopLibraryCardSpec`
//! 29. `replacement.zone.keyword-counter-entry-choice.v1` (oracle `4a7fef1e...`) -> `ReplacementZoneKeywordCounterEntryChoiceV1Spec`
//! 30. `delayed_trigger` (oracle `4a9bfeb2...`) -> `DelayedTriggerSpec`
//! 31. `modification.activation-cost.fixed-generic.v1` (oracle `4abb227a...`) -> `ModificationActivationCostFixedGenericV1Spec`
//! 32. `inspect_target_library` (oracle `4ad09b75...`) -> `InspectTargetLibrarySpec`
//! 33. `explore` (oracle `4b031bb3...`) -> `ExploreSpec`
//! 34. `truthy` (oracle `4b8736e2...`) -> `TruthySpec`
//! 35. `continuous.ability.fixed-query-keyword-grant.v1` (oracle `4b9922b9...`) -> `ContinuousAbilityFixedQueryKeywordGrantV1Spec`
//! 36. `offer_modular_counter_transfer` (oracle `4bd7b380...`) -> `OfferModularCounterTransferSpec`
//! 37. `ability.activated.mana.color-set.v1` (oracle `4c702b96...`) -> `AbilityActivatedManaColorSetV1Spec`
//! 38. `put_card_from_hand` (oracle `4ceb49f3...`) -> `PutCardFromHandSpec`
//! 39. `sacrifice` (oracle `4d80bac5...`) -> `SacrificeSpec`
//! 40. `ability.static.flash.v1` (oracle `4f4a5966...`) -> `AbilityStaticFlashV1Spec`
//! 41. `permission.action.mana-any-type-creature.v1` (oracle `4f890d42...`) -> `PermissionActionManaAnyTypeCreatureV1Spec`
//! 42. `continuous.characteristics.fixed-public-state.v1` (oracle `502575f4...`) -> `ContinuousCharacteristicsFixedPublicStateV1Spec`
//! 43. `next_spell_uncounterable` (oracle `518684d9...`) -> `NextSpellUncounterableSpec`
//! 44. `replacement.life.gain.to_loss.opponent.v1` (oracle `51b114cd...`) -> `ReplacementLifeGainToLossOpponentV1Spec`
//! 45. `shuffle_into_library` (oracle `520b2799...`) -> `ShuffleIntoLibrarySpec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero `todo!`/`unimplemented!`, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `fn has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_sing_11;` alongside sibling `w8_*` modules.
//! 2. In handler dispatch when `ctx.schema_version >= 6`:
//!      - "exile_permanent" => super::w8_bulk_sing_11::parse_exile_permanent_spec(ctx.schema_version, node)
//!      - "attach" => super::w8_bulk_sing_11::parse_attach_spec(ctx.schema_version, node)
//!      - "contains_any" => super::w8_bulk_sing_11::parse_contains_any_spec(ctx.schema_version, node)
//!      - "rule.mana.step-color-retention.v1" => super::w8_bulk_sing_11::parse_rule_mana_step_color_retention_v1_spec(ctx.schema_version, node)
//!      - "continuous.ability.fixed-query-grant.v1" => super::w8_bulk_sing_11::parse_continuous_ability_fixed_query_grant_v1_spec(ctx.schema_version, node)
//!      - "regenerate" => super::w8_bulk_sing_11::parse_regenerate_spec(ctx.schema_version, node)
//!      - "exile_fixed_library_tops_and_cast" => super::w8_bulk_sing_11::parse_exile_fixed_library_tops_and_cast_spec(ctx.schema_version, node)
//!      - "modification.cast-cost.fixed-query.v1" => super::w8_bulk_sing_11::parse_modification_cast_cost_fixed_query_v1_spec(ctx.schema_version, node)
//!      - "casting.lifecycle.fixed-public.v1" => super::w8_bulk_sing_11::parse_casting_lifecycle_fixed_public_v1_spec(ctx.schema_version, node)
//!      - "set_colors" => super::w8_bulk_sing_11::parse_set_colors_spec(ctx.schema_version, node)
//!      - "reveal_until_library_selection" => super::w8_bulk_sing_11::parse_reveal_until_library_selection_spec(ctx.schema_version, node)
//!      - "count_gte" => super::w8_bulk_sing_11::parse_count_gte_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.hand-exile-source.v6" => super::w8_bulk_sing_11::parse_ability_activated_mana_hand_exile_source_v6_spec(ctx.schema_version, node)
//!      - "falsy" => super::w8_bulk_sing_11::parse_falsy_spec(ctx.schema_version, node)
//!      - "modify_all_matching_permanents_until_end_of_turn" => super::w8_bulk_sing_11::parse_modify_all_matching_permanents_until_end_of_turn_spec(ctx.schema_version, node)
//!      - "tap_targets" => super::w8_bulk_sing_11::parse_tap_targets_spec(ctx.schema_version, node)
//!      - "damage_each_opponent" => super::w8_bulk_sing_11::parse_damage_each_opponent_spec(ctx.schema_version, node)
//!      - "replacement.life.loss.multiplier.opponent_own_turn.v1" => super::w8_bulk_sing_11::parse_replacement_life_loss_multiplier_opponent_own_tu_spec(ctx.schema_version, node)
//!      - "replacement.draw.controller_library_random_bottom.v2" => super::w8_bulk_sing_11::parse_replacement_draw_controller_library_random_botto_spec(ctx.schema_version, node)
//!      - "connive" => super::w8_bulk_sing_11::parse_connive_spec(ctx.schema_version, node)
//!      - "continuous.anthem.fixed-query.v2" => super::w8_bulk_sing_11::parse_continuous_anthem_fixed_query_v2_spec(ctx.schema_version, node)
//!      - "ability.static.query-power-toughness-definition.v1" => super::w8_bulk_sing_11::parse_ability_static_query_power_toughness_definition_spec(ctx.schema_version, node)
//!      - "opponent-must-attack-any-defender-v1" => super::w8_bulk_sing_11::parse_opponent_must_attack_any_defender_v1_spec(ctx.schema_version, node)
//!      - "exile" => super::w8_bulk_sing_11::parse_exile_spec(ctx.schema_version, node)
//!      - "time_travel" => super::w8_bulk_sing_11::parse_time_travel_spec(ctx.schema_version, node)
//!      - "replacement.zone.dynamic-self-entry-counter.v1" => super::w8_bulk_sing_11::parse_replacement_zone_dynamic_self_entry_counter_v1_spec(ctx.schema_version, node)
//!      - "exile_public_graveyard_targets" => super::w8_bulk_sing_11::parse_exile_public_graveyard_targets_spec(ctx.schema_version, node)
//!      - "exile_top_library_card" => super::w8_bulk_sing_11::parse_exile_top_library_card_spec(ctx.schema_version, node)
//!      - "replacement.zone.keyword-counter-entry-choice.v1" => super::w8_bulk_sing_11::parse_replacement_zone_keyword_counter_entry_choice_v1_spec(ctx.schema_version, node)
//!      - "delayed_trigger" => super::w8_bulk_sing_11::parse_delayed_trigger_spec(ctx.schema_version, node)
//!      - "modification.activation-cost.fixed-generic.v1" => super::w8_bulk_sing_11::parse_modification_activation_cost_fixed_generic_v1_spec(ctx.schema_version, node)
//!      - "inspect_target_library" => super::w8_bulk_sing_11::parse_inspect_target_library_spec(ctx.schema_version, node)
//!      - "explore" => super::w8_bulk_sing_11::parse_explore_spec(ctx.schema_version, node)
//!      - "truthy" => super::w8_bulk_sing_11::parse_truthy_spec(ctx.schema_version, node)
//!      - "continuous.ability.fixed-query-keyword-grant.v1" => super::w8_bulk_sing_11::parse_continuous_ability_fixed_query_keyword_grant_v1_spec(ctx.schema_version, node)
//!      - "offer_modular_counter_transfer" => super::w8_bulk_sing_11::parse_offer_modular_counter_transfer_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.color-set.v1" => super::w8_bulk_sing_11::parse_ability_activated_mana_color_set_v1_spec(ctx.schema_version, node)
//!      - "put_card_from_hand" => super::w8_bulk_sing_11::parse_put_card_from_hand_spec(ctx.schema_version, node)
//!      - "sacrifice" => super::w8_bulk_sing_11::parse_sacrifice_spec(ctx.schema_version, node)
//!      - "ability.static.flash.v1" => super::w8_bulk_sing_11::parse_ability_static_flash_v1_spec(ctx.schema_version, node)
//!      - "permission.action.mana-any-type-creature.v1" => super::w8_bulk_sing_11::parse_permission_action_mana_any_type_creature_v1_spec(ctx.schema_version, node)
//!      - "continuous.characteristics.fixed-public-state.v1" => super::w8_bulk_sing_11::parse_continuous_characteristics_fixed_public_state_v1_spec(ctx.schema_version, node)
//!      - "next_spell_uncounterable" => super::w8_bulk_sing_11::parse_next_spell_uncounterable_spec(ctx.schema_version, node)
//!      - "replacement.life.gain.to_loss.opponent.v1" => super::w8_bulk_sing_11::parse_replacement_life_gain_to_loss_opponent_v1_spec(ctx.schema_version, node)
//!      - "shuffle_into_library" => super::w8_bulk_sing_11::parse_shuffle_into_library_spec(ctx.schema_version, node)

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_SING_11_SCHEMA_VERSION: u16 = 6;

fn require_schema_v6(schema_version: u16, handler_id: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_SING_11_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{handler_id}: requires schema_version >= {MIN_W8_BULK_SING_11_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    if map.len() != expected.len() {
        return false;
    }
    expected.iter().all(|key| map.contains_key(*key))
}

fn expect_object<'a>(value: &'a Value, handler_id: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{handler_id}: expected JSON object")))
}

fn verify_handler_id(obj: &Map<String, Value>, expected: &str) -> LoweringResult<()> {
    let got = obj.get("handler_id").and_then(Value::as_str).unwrap_or("");
    if got != expected {
        return Err(LoweringError::native(format!(
            "expected handler_id `{expected}`, got `{got}`"
        )));
    }
    Ok(())
}

fn check_exact_keys(obj: &Map<String, Value>, expected: &[&str], handler_id: &str) -> LoweringResult<()> {
    if !has_exact_keys(obj, expected) {
        let mut got: Vec<&str> = obj.keys().map(String::as_str).collect();
        got.sort_unstable();
        return Err(LoweringError::native(format!(
            "{handler_id}: unexpected keys {got:?}, expected {expected:?}"
        )));
    }
    Ok(())
}

fn parse_strict_node<T: for<'de> Deserialize<'de>>(
    schema_version: u16,
    value: &Value,
    handler_id: &str,
    expected_keys: &[&str],
) -> LoweringResult<T> {
    require_schema_v6(schema_version, handler_id)?;
    let obj = expect_object(value, handler_id)?;
    verify_handler_id(obj, handler_id)?;
    check_exact_keys(obj, expected_keys, handler_id)?;
    serde_json::from_value::<T>(value.clone())
        .map_err(|err| LoweringError::native(format!("{handler_id}: invalid spec payload: {err}")))
}

// ---------------------------------------------------------------------------
// Typed Strict Specs & Validators (45 Singleton Handlers)
// ---------------------------------------------------------------------------

// [01] exile_permanent (kind: op)
const KEYS_01: &[&str] = &["card", "handler_id", "op", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePermanentSpec {
    pub card: String,
    pub handler_id: String,
    pub op: String,
    pub schema_version: u16,
}

pub fn parse_exile_permanent_spec(schema_version: u16, value: &Value) -> LoweringResult<ExilePermanentSpec> {
    parse_strict_node::<ExilePermanentSpec>(schema_version, value, "exile_permanent", KEYS_01)
}

// [02] attach (kind: op)
const KEYS_02: &[&str] = &["creature", "equipment", "handler_id", "op", "reason", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AttachSpec {
    pub creature: String,
    pub equipment: String,
    pub handler_id: String,
    pub op: String,
    pub reason: String,
    pub schema_version: u16,
}

pub fn parse_attach_spec(schema_version: u16, value: &Value) -> LoweringResult<AttachSpec> {
    parse_strict_node::<AttachSpec>(schema_version, value, "attach", KEYS_02)
}

// [03] contains_any (kind: op)
const KEYS_03: &[&str] = &["field", "handler_id", "op", "schema_version", "value"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContainsAnySpec {
    pub field: String,
    pub handler_id: String,
    pub op: String,
    pub schema_version: u16,
    pub value: Vec<Value>,
}

pub fn parse_contains_any_spec(schema_version: u16, value: &Value) -> LoweringResult<ContainsAnySpec> {
    parse_strict_node::<ContainsAnySpec>(schema_version, value, "contains_any", KEYS_03)
}

// [04] rule.mana.step-color-retention.v1 (kind: handler_id)
const KEYS_04: &[&str] = &["event", "handler_id", "mode", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RuleManaStepColorRetentionV1Spec {
    pub event: String,
    pub handler_id: String,
    pub mode: String,
    pub schema_version: u16,
}

pub fn parse_rule_mana_step_color_retention_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<RuleManaStepColorRetentionV1Spec> {
    parse_strict_node::<RuleManaStepColorRetentionV1Spec>(schema_version, value, "rule.mana.step-color-retention.v1", KEYS_04)
}

// [05] continuous.ability.fixed-query-grant.v1 (kind: handler_id)
const KEYS_05: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryGrantV1Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: u16,
}

pub fn parse_continuous_ability_fixed_query_grant_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ContinuousAbilityFixedQueryGrantV1Spec> {
    parse_strict_node::<ContinuousAbilityFixedQueryGrantV1Spec>(schema_version, value, "continuous.ability.fixed-query-grant.v1", KEYS_05)
}

// [06] regenerate (kind: op)
const KEYS_06: &[&str] = &["card", "handler_id", "op", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RegenerateSpec {
    pub card: String,
    pub handler_id: String,
    pub op: String,
    pub schema_version: u16,
}

pub fn parse_regenerate_spec(schema_version: u16, value: &Value) -> LoweringResult<RegenerateSpec> {
    parse_strict_node::<RegenerateSpec>(schema_version, value, "regenerate", KEYS_06)
}

// [07] exile_fixed_library_tops_and_cast (kind: op)
const KEYS_07: &[&str] = &["count", "duration", "handler_id", "op", "player", "schema_version", "scope"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileFixedLibraryTopsAndCastSpec {
    pub count: i64,
    pub duration: String,
    pub handler_id: String,
    pub op: String,
    pub player: String,
    pub schema_version: u16,
    pub scope: String,
}

pub fn parse_exile_fixed_library_tops_and_cast_spec(schema_version: u16, value: &Value) -> LoweringResult<ExileFixedLibraryTopsAndCastSpec> {
    parse_strict_node::<ExileFixedLibraryTopsAndCastSpec>(schema_version, value, "exile_fixed_library_tops_and_cast", KEYS_07)
}

// [08] modification.cast-cost.fixed-query.v1 (kind: handler_id)
const KEYS_08: &[&str] = &["event", "handler_id", "modifier", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationCastCostFixedQueryV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: u16,
}

pub fn parse_modification_cast_cost_fixed_query_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ModificationCastCostFixedQueryV1Spec> {
    parse_strict_node::<ModificationCastCostFixedQueryV1Spec>(schema_version, value, "modification.cast-cost.fixed-query.v1", KEYS_08)
}

// [09] casting.lifecycle.fixed-public.v1 (kind: handler_id)
const KEYS_09: &[&str] = &["event", "handler_id", "lifecycle", "requires_complete_card_program", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastingLifecycleFixedPublicV1Spec {
    pub event: String,
    pub handler_id: String,
    pub lifecycle: Value,
    pub requires_complete_card_program: bool,
    pub schema_version: u16,
}

pub fn parse_casting_lifecycle_fixed_public_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<CastingLifecycleFixedPublicV1Spec> {
    parse_strict_node::<CastingLifecycleFixedPublicV1Spec>(schema_version, value, "casting.lifecycle.fixed-public.v1", KEYS_09)
}

// [10] set_colors (kind: op)
const KEYS_10: &[&str] = &["handler_id", "op", "schema_version", "values"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SetColorsSpec {
    pub handler_id: String,
    pub op: String,
    pub schema_version: u16,
    pub values: Vec<Value>,
}

pub fn parse_set_colors_spec(schema_version: u16, value: &Value) -> LoweringResult<SetColorsSpec> {
    parse_strict_node::<SetColorsSpec>(schema_version, value, "set_colors", KEYS_10)
}

// [11] reveal_until_library_selection (kind: op)
const KEYS_11: &[&str] = &["entry_tapped", "handler_id", "op", "player", "predicate_groups", "remainder_destination", "remainder_order", "schema_version", "selected_destination", "selection", "stop_count"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RevealUntilLibrarySelectionSpec {
    pub entry_tapped: bool,
    pub handler_id: String,
    pub op: String,
    pub player: String,
    pub predicate_groups: Vec<Value>,
    pub remainder_destination: String,
    pub remainder_order: String,
    pub schema_version: u16,
    pub selected_destination: String,
    pub selection: String,
    pub stop_count: i64,
}

pub fn parse_reveal_until_library_selection_spec(schema_version: u16, value: &Value) -> LoweringResult<RevealUntilLibrarySelectionSpec> {
    parse_strict_node::<RevealUntilLibrarySelectionSpec>(schema_version, value, "reveal_until_library_selection", KEYS_11)
}

// [12] count_gte (kind: op)
const KEYS_12: &[&str] = &["field", "handler_id", "op", "schema_version", "value"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CountGteSpec {
    pub field: String,
    pub handler_id: String,
    pub op: String,
    pub schema_version: u16,
    pub value: i64,
}

pub fn parse_count_gte_spec(schema_version: u16, value: &Value) -> LoweringResult<CountGteSpec> {
    parse_strict_node::<CountGteSpec>(schema_version, value, "count_gte", KEYS_12)
}

// [13] ability.activated.mana.hand-exile-source.v6 (kind: handler_id)
const KEYS_13: &[&str] = &["ability", "event", "handler_id", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaHandExileSourceV6Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: u16,
}

pub fn parse_ability_activated_mana_hand_exile_source_v6_spec(schema_version: u16, value: &Value) -> LoweringResult<AbilityActivatedManaHandExileSourceV6Spec> {
    parse_strict_node::<AbilityActivatedManaHandExileSourceV6Spec>(schema_version, value, "ability.activated.mana.hand-exile-source.v6", KEYS_13)
}

// [14] falsy (kind: op)
const KEYS_14: &[&str] = &["field", "handler_id", "op", "schema_version", "value"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FalsySpec {
    pub field: String,
    pub handler_id: String,
    pub op: String,
    pub schema_version: u16,
    pub value: bool,
}

pub fn parse_falsy_spec(schema_version: u16, value: &Value) -> LoweringResult<FalsySpec> {
    parse_strict_node::<FalsySpec>(schema_version, value, "falsy", KEYS_14)
}

// [15] modify_all_matching_permanents_until_end_of_turn (kind: op)
const KEYS_15: &[&str] = &["handler_id", "op", "power", "predicate", "schema_version", "toughness"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyAllMatchingPermanentsUntilEndOfTurnSpec {
    pub handler_id: String,
    pub op: String,
    pub power: i64,
    pub predicate: Value,
    pub schema_version: u16,
    pub toughness: i64,
}

pub fn parse_modify_all_matching_permanents_until_end_of_turn_spec(schema_version: u16, value: &Value) -> LoweringResult<ModifyAllMatchingPermanentsUntilEndOfTurnSpec> {
    parse_strict_node::<ModifyAllMatchingPermanentsUntilEndOfTurnSpec>(schema_version, value, "modify_all_matching_permanents_until_end_of_turn", KEYS_15)
}

// [16] tap_targets (kind: op)
const KEYS_16: &[&str] = &["cards", "handler_id", "maximum_targets", "op", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TapTargetsSpec {
    pub cards: String,
    pub handler_id: String,
    pub maximum_targets: i64,
    pub op: String,
    pub schema_version: u16,
}

pub fn parse_tap_targets_spec(schema_version: u16, value: &Value) -> LoweringResult<TapTargetsSpec> {
    parse_strict_node::<TapTargetsSpec>(schema_version, value, "tap_targets", KEYS_16)
}

// [17] damage_each_opponent (kind: op)
const KEYS_17: &[&str] = &["amount", "handler_id", "op", "schema_version", "source"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageEachOpponentSpec {
    pub amount: i64,
    pub handler_id: String,
    pub op: String,
    pub schema_version: u16,
    pub source: String,
}

pub fn parse_damage_each_opponent_spec(schema_version: u16, value: &Value) -> LoweringResult<DamageEachOpponentSpec> {
    parse_strict_node::<DamageEachOpponentSpec>(schema_version, value, "damage_each_opponent", KEYS_17)
}

// [18] replacement.life.loss.multiplier.opponent_own_turn.v1 (kind: handler_id)
const KEYS_18: &[&str] = &["event", "handler_id", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementLifeLossMultiplierOpponentOwnTuSpec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: u16,
}

pub fn parse_replacement_life_loss_multiplier_opponent_own_tu_spec(schema_version: u16, value: &Value) -> LoweringResult<ReplacementLifeLossMultiplierOpponentOwnTuSpec> {
    parse_strict_node::<ReplacementLifeLossMultiplierOpponentOwnTuSpec>(schema_version, value, "replacement.life.loss.multiplier.opponent_own_turn.v1", KEYS_18)
}

// [19] replacement.draw.controller_library_random_bottom.v2 (kind: handler_id)
const KEYS_19: &[&str] = &["condition", "event", "handler_id", "modification", "requires_complete_card_program", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementDrawControllerLibraryRandomBottoSpec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modification: Value,
    pub requires_complete_card_program: bool,
    pub schema_version: u16,
}

pub fn parse_replacement_draw_controller_library_random_botto_spec(schema_version: u16, value: &Value) -> LoweringResult<ReplacementDrawControllerLibraryRandomBottoSpec> {
    parse_strict_node::<ReplacementDrawControllerLibraryRandomBottoSpec>(schema_version, value, "replacement.draw.controller_library_random_bottom.v2", KEYS_19)
}

// [20] connive (kind: op)
const KEYS_20: &[&str] = &["card", "handler_id", "op", "player", "schema_version", "spec"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ConniveSpec {
    pub card: String,
    pub handler_id: String,
    pub op: String,
    pub player: String,
    pub schema_version: u16,
    pub spec: Value,
}

pub fn parse_connive_spec(schema_version: u16, value: &Value) -> LoweringResult<ConniveSpec> {
    parse_strict_node::<ConniveSpec>(schema_version, value, "connive", KEYS_20)
}

// [21] continuous.anthem.fixed-query.v2 (kind: handler_id)
const KEYS_21: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAnthemFixedQueryV2Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: u16,
}

pub fn parse_continuous_anthem_fixed_query_v2_spec(schema_version: u16, value: &Value) -> LoweringResult<ContinuousAnthemFixedQueryV2Spec> {
    parse_strict_node::<ContinuousAnthemFixedQueryV2Spec>(schema_version, value, "continuous.anthem.fixed-query.v2", KEYS_21)
}

// [22] ability.static.query-power-toughness-definition.v1 (kind: handler_id)
const KEYS_22: &[&str] = &["event", "fragment", "handler_id", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticQueryPowerToughnessDefinitionSpec {
    pub event: String,
    pub fragment: Value,
    pub handler_id: String,
    pub schema_version: u16,
}

pub fn parse_ability_static_query_power_toughness_definition_spec(schema_version: u16, value: &Value) -> LoweringResult<AbilityStaticQueryPowerToughnessDefinitionSpec> {
    parse_strict_node::<AbilityStaticQueryPowerToughnessDefinitionSpec>(schema_version, value, "ability.static.query-power-toughness-definition.v1", KEYS_22)
}

// [23] opponent-must-attack-any-defender-v1 (kind: template_id)
const KEYS_23: &[&str] = &["ability_id", "active_zone", "event", "face_id", "handler_id", "schema_version", "template_id"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OpponentMustAttackAnyDefenderV1Spec {
    pub ability_id: String,
    pub active_zone: String,
    pub event: String,
    pub face_id: String,
    pub handler_id: String,
    pub schema_version: u16,
    pub template_id: String,
}

pub fn parse_opponent_must_attack_any_defender_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<OpponentMustAttackAnyDefenderV1Spec> {
    parse_strict_node::<OpponentMustAttackAnyDefenderV1Spec>(schema_version, value, "opponent-must-attack-any-defender-v1", KEYS_23)
}

// [24] exile (kind: op)
const KEYS_24: &[&str] = &["handler_id", "op", "schema_version", "stack_spell_exile", "stacks"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileSpec {
    pub handler_id: String,
    pub op: String,
    pub schema_version: u16,
    pub stack_spell_exile: Value,
    pub stacks: String,
}

pub fn parse_exile_spec(schema_version: u16, value: &Value) -> LoweringResult<ExileSpec> {
    parse_strict_node::<ExileSpec>(schema_version, value, "exile", KEYS_24)
}

// [25] time_travel (kind: op)
const KEYS_25: &[&str] = &["handler_id", "op", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TimeTravelSpec {
    pub handler_id: String,
    pub op: String,
    pub schema_version: u16,
}

pub fn parse_time_travel_spec(schema_version: u16, value: &Value) -> LoweringResult<TimeTravelSpec> {
    parse_strict_node::<TimeTravelSpec>(schema_version, value, "time_travel", KEYS_25)
}

// [26] replacement.zone.dynamic-self-entry-counter.v1 (kind: handler_id)
const KEYS_26: &[&str] = &["amount_spec", "counter_name", "event", "handler_id", "rule_id", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneDynamicSelfEntryCounterV1Spec {
    pub amount_spec: Value,
    pub counter_name: String,
    pub event: String,
    pub handler_id: String,
    pub rule_id: String,
    pub schema_version: u16,
}

pub fn parse_replacement_zone_dynamic_self_entry_counter_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ReplacementZoneDynamicSelfEntryCounterV1Spec> {
    parse_strict_node::<ReplacementZoneDynamicSelfEntryCounterV1Spec>(schema_version, value, "replacement.zone.dynamic-self-entry-counter.v1", KEYS_26)
}

// [27] exile_public_graveyard_targets (kind: op)
const KEYS_27: &[&str] = &["cards", "handler_id", "maximum_targets", "op", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExilePublicGraveyardTargetsSpec {
    pub cards: String,
    pub handler_id: String,
    pub maximum_targets: i64,
    pub op: String,
    pub schema_version: u16,
}

pub fn parse_exile_public_graveyard_targets_spec(schema_version: u16, value: &Value) -> LoweringResult<ExilePublicGraveyardTargetsSpec> {
    parse_strict_node::<ExilePublicGraveyardTargetsSpec>(schema_version, value, "exile_public_graveyard_targets", KEYS_27)
}

// [28] exile_top_library_card (kind: op)
const KEYS_28: &[&str] = &["handler_id", "op", "player", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileTopLibraryCardSpec {
    pub handler_id: String,
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_exile_top_library_card_spec(schema_version: u16, value: &Value) -> LoweringResult<ExileTopLibraryCardSpec> {
    parse_strict_node::<ExileTopLibraryCardSpec>(schema_version, value, "exile_top_library_card", KEYS_28)
}

// [29] replacement.zone.keyword-counter-entry-choice.v1 (kind: handler_id)
const KEYS_29: &[&str] = &["counter_names", "event", "handler_id", "rule_id", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneKeywordCounterEntryChoiceV1Spec {
    pub counter_names: Vec<Value>,
    pub event: String,
    pub handler_id: String,
    pub rule_id: String,
    pub schema_version: u16,
}

pub fn parse_replacement_zone_keyword_counter_entry_choice_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ReplacementZoneKeywordCounterEntryChoiceV1Spec> {
    parse_strict_node::<ReplacementZoneKeywordCounterEntryChoiceV1Spec>(schema_version, value, "replacement.zone.keyword-counter-entry-choice.v1", KEYS_29)
}

// [30] delayed_trigger (kind: op)
const KEYS_30: &[&str] = &["fixed_combats_after_main", "handler_id", "op", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DelayedTriggerSpec {
    pub fixed_combats_after_main: i64,
    pub handler_id: String,
    pub op: String,
    pub schema_version: u16,
}

pub fn parse_delayed_trigger_spec(schema_version: u16, value: &Value) -> LoweringResult<DelayedTriggerSpec> {
    parse_strict_node::<DelayedTriggerSpec>(schema_version, value, "delayed_trigger", KEYS_30)
}

// [31] modification.activation-cost.fixed-generic.v1 (kind: handler_id)
const KEYS_31: &[&str] = &["event", "handler_id", "modifier", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModificationActivationCostFixedGenericV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: u16,
}

pub fn parse_modification_activation_cost_fixed_generic_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ModificationActivationCostFixedGenericV1Spec> {
    parse_strict_node::<ModificationActivationCostFixedGenericV1Spec>(schema_version, value, "modification.activation-cost.fixed-generic.v1", KEYS_31)
}

// [32] inspect_target_library (kind: op)
const KEYS_32: &[&str] = &["handler_id", "inspection", "op", "player", "schema_version", "target"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct InspectTargetLibrarySpec {
    pub handler_id: String,
    pub inspection: Value,
    pub op: String,
    pub player: String,
    pub schema_version: u16,
    pub target: String,
}

pub fn parse_inspect_target_library_spec(schema_version: u16, value: &Value) -> LoweringResult<InspectTargetLibrarySpec> {
    parse_strict_node::<InspectTargetLibrarySpec>(schema_version, value, "inspect_target_library", KEYS_32)
}

// [33] explore (kind: op)
const KEYS_33: &[&str] = &["card", "handler_id", "op", "player", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExploreSpec {
    pub card: String,
    pub handler_id: String,
    pub op: String,
    pub player: String,
    pub schema_version: u16,
}

pub fn parse_explore_spec(schema_version: u16, value: &Value) -> LoweringResult<ExploreSpec> {
    parse_strict_node::<ExploreSpec>(schema_version, value, "explore", KEYS_33)
}

// [34] truthy (kind: op)
const KEYS_34: &[&str] = &["field", "handler_id", "op", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TruthySpec {
    pub field: String,
    pub handler_id: String,
    pub op: String,
    pub schema_version: u16,
}

pub fn parse_truthy_spec(schema_version: u16, value: &Value) -> LoweringResult<TruthySpec> {
    parse_strict_node::<TruthySpec>(schema_version, value, "truthy", KEYS_34)
}

// [35] continuous.ability.fixed-query-keyword-grant.v1 (kind: handler_id)
const KEYS_35: &[&str] = &["condition", "event", "handler_id", "modifier", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousAbilityFixedQueryKeywordGrantV1Spec {
    pub condition: Value,
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub schema_version: u16,
}

pub fn parse_continuous_ability_fixed_query_keyword_grant_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ContinuousAbilityFixedQueryKeywordGrantV1Spec> {
    parse_strict_node::<ContinuousAbilityFixedQueryKeywordGrantV1Spec>(schema_version, value, "continuous.ability.fixed-query-keyword-grant.v1", KEYS_35)
}

// [36] offer_modular_counter_transfer (kind: op)
const KEYS_36: &[&str] = &["amount", "card", "counter_snapshot", "handler_id", "op", "player", "rule_id", "schema_version", "source"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferModularCounterTransferSpec {
    pub amount: String,
    pub card: String,
    pub counter_snapshot: String,
    pub handler_id: String,
    pub op: String,
    pub player: String,
    pub rule_id: String,
    pub schema_version: u16,
    pub source: String,
}

pub fn parse_offer_modular_counter_transfer_spec(schema_version: u16, value: &Value) -> LoweringResult<OfferModularCounterTransferSpec> {
    parse_strict_node::<OfferModularCounterTransferSpec>(schema_version, value, "offer_modular_counter_transfer", KEYS_36)
}

// [37] ability.activated.mana.color-set.v1 (kind: handler_id)
const KEYS_37: &[&str] = &["ability", "event", "handler_id", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaColorSetV1Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: u16,
}

pub fn parse_ability_activated_mana_color_set_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<AbilityActivatedManaColorSetV1Spec> {
    parse_strict_node::<AbilityActivatedManaColorSetV1Spec>(schema_version, value, "ability.activated.mana.color-set.v1", KEYS_37)
}

// [38] put_card_from_hand (kind: op)
const KEYS_38: &[&str] = &["handler_id", "op", "player", "query", "schema_version", "tapped"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PutCardFromHandSpec {
    pub handler_id: String,
    pub op: String,
    pub player: String,
    pub query: Value,
    pub schema_version: u16,
    pub tapped: bool,
}

pub fn parse_put_card_from_hand_spec(schema_version: u16, value: &Value) -> LoweringResult<PutCardFromHandSpec> {
    parse_strict_node::<PutCardFromHandSpec>(schema_version, value, "put_card_from_hand", KEYS_38)
}

// [39] sacrifice (kind: op)
const KEYS_39: &[&str] = &["card", "handler_id", "op", "schema_version", "target_sacrifice_power_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SacrificeSpec {
    pub card: String,
    pub handler_id: String,
    pub op: String,
    pub schema_version: u16,
    pub target_sacrifice_power_version: i64,
}

pub fn parse_sacrifice_spec(schema_version: u16, value: &Value) -> LoweringResult<SacrificeSpec> {
    parse_strict_node::<SacrificeSpec>(schema_version, value, "sacrifice", KEYS_39)
}

// [40] ability.static.flash.v1 (kind: handler_id)
const KEYS_40: &[&str] = &["event", "handler_id", "permission", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticFlashV1Spec {
    pub event: String,
    pub handler_id: String,
    pub permission: Value,
    pub schema_version: u16,
}

pub fn parse_ability_static_flash_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<AbilityStaticFlashV1Spec> {
    parse_strict_node::<AbilityStaticFlashV1Spec>(schema_version, value, "ability.static.flash.v1", KEYS_40)
}

// [41] permission.action.mana-any-type-creature.v1 (kind: handler_id)
const KEYS_41: &[&str] = &["event", "handler_id", "permission", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionActionManaAnyTypeCreatureV1Spec {
    pub event: String,
    pub handler_id: String,
    pub permission: String,
    pub schema_version: u16,
}

pub fn parse_permission_action_mana_any_type_creature_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<PermissionActionManaAnyTypeCreatureV1Spec> {
    parse_strict_node::<PermissionActionManaAnyTypeCreatureV1Spec>(schema_version, value, "permission.action.mana-any-type-creature.v1", KEYS_41)
}

// [42] continuous.characteristics.fixed-public-state.v1 (kind: handler_id)
const KEYS_42: &[&str] = &["event", "handler_id", "modifier", "recipient", "schema_version", "source_condition", "target"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousCharacteristicsFixedPublicStateV1Spec {
    pub event: String,
    pub handler_id: String,
    pub modifier: Value,
    pub recipient: Value,
    pub schema_version: u16,
    pub source_condition: Value,
    pub target: Value,
}

pub fn parse_continuous_characteristics_fixed_public_state_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ContinuousCharacteristicsFixedPublicStateV1Spec> {
    parse_strict_node::<ContinuousCharacteristicsFixedPublicStateV1Spec>(schema_version, value, "continuous.characteristics.fixed-public-state.v1", KEYS_42)
}

// [43] next_spell_uncounterable (kind: op)
const KEYS_43: &[&str] = &["handler_id", "op", "player", "schema_version", "scope"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NextSpellUncounterableSpec {
    pub handler_id: String,
    pub op: String,
    pub player: String,
    pub schema_version: u16,
    pub scope: String,
}

pub fn parse_next_spell_uncounterable_spec(schema_version: u16, value: &Value) -> LoweringResult<NextSpellUncounterableSpec> {
    parse_strict_node::<NextSpellUncounterableSpec>(schema_version, value, "next_spell_uncounterable", KEYS_43)
}

// [44] replacement.life.gain.to_loss.opponent.v1 (kind: handler_id)
const KEYS_44: &[&str] = &["event", "handler_id", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementLifeGainToLossOpponentV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: u16,
}

pub fn parse_replacement_life_gain_to_loss_opponent_v1_spec(schema_version: u16, value: &Value) -> LoweringResult<ReplacementLifeGainToLossOpponentV1Spec> {
    parse_strict_node::<ReplacementLifeGainToLossOpponentV1Spec>(schema_version, value, "replacement.life.gain.to_loss.opponent.v1", KEYS_44)
}

// [45] shuffle_into_library (kind: op)
const KEYS_45: &[&str] = &["card", "handler_id", "op", "schema_version"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ShuffleIntoLibrarySpec {
    pub card: Value,
    pub handler_id: String,
    pub op: String,
    pub schema_version: u16,
}

pub fn parse_shuffle_into_library_spec(schema_version: u16, value: &Value) -> LoweringResult<ShuffleIntoLibrarySpec> {
    parse_strict_node::<ShuffleIntoLibrarySpec>(schema_version, value, "shuffle_into_library", KEYS_45)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn batch_01_parses_specs_01_to_05() {
        let v = json!({"card": "$target.0", "handler_id": "exile_permanent", "op": "exile_permanent", "schema_version": 6});
        let parsed = parse_exile_permanent_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"creature": "$target.0", "equipment": "$source.zone_object", "handler_id": "attach", "op": "attach", "reason": "Equip", "schema_version": 6});
        let parsed = parse_attach_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"field": "types", "handler_id": "contains_any", "op": "contains_any", "schema_version": 6, "value": ["creature", "artifact"]});
        let parsed = parse_contains_any_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"event": "mana.step.retention", "handler_id": "rule.mana.step-color-retention.v1", "mode": "all_players_keep_mana", "schema_version": 6});
        let parsed = parse_rule_mana_step_color_retention_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"condition": {"exclude_source": false, "predicate": {"colorless": null, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "state_predicate": {"attacking": null, "blocking": null, "counter_name": null, "enchanted": null, "entered_this_turn": false, "equipped": null, "minimum_counter_count": null, "modified": true, "monstrous": null, "tapped": null}, "subtypes_all": [], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "target_controller": "source_controller"}, "event": "characteristics.evaluate", "handler_id": "continuous.ability.fixed-query-grant.v1", "modifier": {"add_abilities": [], "add_ability_fragments": [{"kind": "defender_attack_permission", "value": {"schema_version": 1}}]}, "schema_version": 6});
        let parsed = parse_continuous_ability_fixed_query_grant_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_02_parses_specs_06_to_10() {
        let v = json!({"card": "$source.zone_object", "handler_id": "regenerate", "op": "regenerate", "schema_version": 6});
        let parsed = parse_regenerate_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"count": 2, "duration": "until_end_of_next_turn", "handler_id": "exile_fixed_library_tops_and_cast", "op": "exile_fixed_library_tops_and_cast", "player": "$controller", "schema_version": 6, "scope": "controller_chosen_impulse"});
        let parsed = parse_exile_fixed_library_tops_and_cast_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"event": "cast.cost.modify", "handler_id": "modification.cast-cost.fixed-query.v1", "modifier": {"affected_controller": "source_controller", "cast_origin_zones": [], "excluded_cast_origin_zones": [], "mana_adjustment": {"B": 1}, "maximum_mana_value": null, "minimum_mana_value": null, "multiplier": null, "ordinal": "any", "predicates_any": [{"colors_all": ["B"], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": []}], "schema_version": 2, "turn_relation": "any"}, "schema_version": 6});
        let parsed = parse_modification_cast_cost_fixed_query_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"event": "cast.cost", "handler_id": "casting.lifecycle.fixed-public.v1", "lifecycle": {"ability_id": "ab3", "cost_text": "{1}{W}", "kind": "warp", "line_index": 2, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 1}, "oracle_line": "Warp {1}{W} (You may cast this card from your hand for its warp cost. Exile this creature at the beginning of the next end step, then you may cast it from exile on a later turn.)", "schema_version": 1}, "requires_complete_card_program": true, "schema_version": 6});
        let parsed = parse_casting_lifecycle_fixed_public_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"handler_id": "set_colors", "op": "set_colors", "schema_version": 6, "values": ["W"]});
        let parsed = parse_set_colors_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_03_parses_specs_11_to_15() {
        let v = json!({"entry_tapped": true, "handler_id": "reveal_until_library_selection", "op": "reveal_until_library_selection", "player": "$controller", "predicate_groups": [[{"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": ["land"], "zones": ["library"]}]], "remainder_destination": "library_bottom", "remainder_order": "random", "schema_version": 6, "selected_destination": "battlefield", "selection": "matching", "stop_count": 1});
        let parsed = parse_reveal_until_library_selection_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"field": "colors", "handler_id": "count_gte", "op": "count_gte", "schema_version": 6, "value": 2});
        let parsed = parse_count_gte_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability": {"ability_id": "ab1", "cost_text": "Exile this card from your hand", "effect_text": "Add {R}.", "exile_source_from_hand": true, "life_payment": 0, "line_index": 0, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "modes": [{"bundle": {"B": 0, "C": 0, "G": 0, "R": 1, "U": 0, "W": 0}}], "oracle_line": "Exile this card from your hand: Add {R}.", "sacrifice_source": false, "tap_source": false}, "event": "activate", "handler_id": "ability.activated.mana.hand-exile-source.v6", "schema_version": 6});
        let parsed = parse_ability_activated_mana_hand_exile_source_v6_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"field": "tapped", "handler_id": "falsy", "op": "falsy", "schema_version": 6, "value": true});
        let parsed = parse_falsy_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"handler_id": "modify_all_matching_permanents_until_end_of_turn", "op": "modify_all_matching_permanents_until_end_of_turn", "power": 2, "predicate": {"colors_all": [], "colors_any": [], "controller": "$controller", "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "schema_version": 6, "toughness": 0});
        let parsed = parse_modify_all_matching_permanents_until_end_of_turn_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_04_parses_specs_16_to_20() {
        let v = json!({"cards": "$targets", "handler_id": "tap_targets", "maximum_targets": 2, "op": "tap_targets", "schema_version": 6});
        let parsed = parse_tap_targets_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"amount": 1, "handler_id": "damage_each_opponent", "op": "damage_each_opponent", "schema_version": 6, "source": "$source"});
        let parsed = parse_damage_each_opponent_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"event": "life.change", "handler_id": "replacement.life.loss.multiplier.opponent_own_turn.v1", "schema_version": 6});
        let parsed = parse_replacement_life_loss_multiplier_opponent_own_tu_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"condition": {"affected_player_relation": "source_controller"}, "event": "draw", "handler_id": "replacement.draw.controller_library_random_bottom.v2", "modification": {"operation": "replace_draw_with_library_choice", "remainder_order": "random"}, "requires_complete_card_program": true, "schema_version": 6});
        let parsed = parse_replacement_draw_controller_library_random_botto_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"card": "$target.0", "handler_id": "connive", "op": "connive", "player": "$target.current_controller.0", "schema_version": 6, "spec": {"count": 1, "schema_version": 1}});
        let parsed = parse_connive_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_05_parses_specs_21_to_25() {
        let v = json!({"condition": {"exclude_source": false, "predicate": {"colorless": null, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "state_predicate": {"attacking": true, "blocking": null, "counter_name": null, "enchanted": null, "entered_this_turn": false, "equipped": null, "minimum_counter_count": null, "modified": null, "monstrous": null, "tapped": null}, "subtypes_all": [], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "target_controller": "source_controller"}, "event": "characteristics.evaluate", "handler_id": "continuous.anthem.fixed-query.v2", "modifier": {"power": 2, "toughness": 0}, "schema_version": 6});
        let parsed = parse_continuous_anthem_fixed_query_v2_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"event": "continuous", "fragment": {"kind": "query_power_toughness_definition", "value": {"define_power": true, "define_toughness": true, "quantity": {"counter_name": null, "exclude_attached_object": false, "exclude_source": false, "mana_colors": [], "multiplier": 2, "offset": 0, "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["land"], "types_any": [], "zones": ["battlefield"]}, "reduction": "distinct_basic_land_types", "schema_version": 2, "scope": "controller_zone"}, "schema_version": 1}}, "handler_id": "ability.static.query-power-toughness-definition.v1", "schema_version": 6});
        let parsed = parse_ability_static_query_power_toughness_definition_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability_id": "static:front:n2", "active_zone": "stack", "event": "resolve", "face_id": "front", "handler_id": "opponent-must-attack-any-defender-v1", "schema_version": 6, "template_id": "opponent-must-attack-any-defender-v1"});
        let parsed = parse_opponent_must_attack_any_defender_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"handler_id": "exile", "op": "exile", "schema_version": 6, "stack_spell_exile": {"schema_version": 1, "scope": "selected_spells"}, "stacks": "$targets"});
        let parsed = parse_exile_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"handler_id": "time_travel", "op": "time_travel", "schema_version": 6});
        let parsed = parse_time_travel_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_06_parses_specs_26_to_30() {
        let v = json!({"amount_spec": {"calculation": "fixed_if_at_least", "coefficient": 1, "minimum": 1, "offset": 0, "quantity": null, "value_source": "controller_attacked"}, "counter_name": "+1/+1", "event": "zone.change", "handler_id": "replacement.zone.dynamic-self-entry-counter.v1", "rule_id": "614.1c", "schema_version": 6});
        let parsed = parse_replacement_zone_dynamic_self_entry_counter_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"cards": "$targets", "handler_id": "exile_public_graveyard_targets", "maximum_targets": 3, "op": "exile_public_graveyard_targets", "schema_version": 6});
        let parsed = parse_exile_public_graveyard_targets_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"handler_id": "exile_top_library_card", "op": "exile_top_library_card", "player": "$context.target", "schema_version": 6});
        let parsed = parse_exile_top_library_card_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"counter_names": ["trample", "menace"], "event": "zone.change", "handler_id": "replacement.zone.keyword-counter-entry-choice.v1", "rule_id": "122.1b", "schema_version": 6});
        let parsed = parse_replacement_zone_keyword_counter_entry_choice_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"fixed_combats_after_main": 2, "handler_id": "delayed_trigger", "op": "delayed_trigger", "schema_version": 6});
        let parsed = parse_delayed_trigger_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_07_parses_specs_31_to_35() {
        let v = json!({"event": "activation.mana_cost.modify", "handler_id": "modification.activation-cost.fixed-generic.v1", "modifier": {"ability_scope": "room_unlock", "controller_relation": "source_controller", "generic_adjustment": -1, "minimum_mana": 0, "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": []}, "schema_version": 1, "subject_relation": "any"}, "schema_version": 6});
        let parsed = parse_modification_activation_cost_fixed_generic_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"handler_id": "inspect_target_library", "inspection": {"count": 1, "mode": "may_graveyard", "opponent_only": false, "schema_version": 1}, "op": "inspect_target_library", "player": "$controller", "schema_version": 6, "target": "$target.0"});
        let parsed = parse_inspect_target_library_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"card": "$target.0", "handler_id": "explore", "op": "explore", "player": "$target.controller.0", "schema_version": 6});
        let parsed = parse_explore_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"field": "increment_paid_mana_exceeds_source_size", "handler_id": "truthy", "op": "truthy", "schema_version": 6});
        let parsed = parse_truthy_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"condition": {"exclude_source": false, "predicate": {"colors_all": ["W"], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": ["legendary"], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "target_controller": "source_controller"}, "event": "characteristics.evaluate", "handler_id": "continuous.ability.fixed-query-keyword-grant.v1", "modifier": {"add_abilities": ["Bands With Other Legendary Creatures"]}, "schema_version": 6});
        let parsed = parse_continuous_ability_fixed_query_keyword_grant_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_08_parses_specs_36_to_40() {
        let v = json!({"amount": "$context.modular_counter_count", "card": "$target.0", "counter_snapshot": "$context.modular_counter_snapshot", "handler_id": "offer_modular_counter_transfer", "op": "offer_modular_counter_transfer", "player": "$controller", "rule_id": "702.43a", "schema_version": 6, "source": "$stack"});
        let parsed = parse_offer_modular_counter_transfer_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"ability": {"ability_id": "ab2", "cost_text": "{T}", "effect_text": "Choose a color of a card in your graveyard. Add one mana of that color.", "life_payment": 0, "line_index": 1, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0}, "oracle_line": "{T}: Choose a color of a card in your graveyard. Add one mana of that color.", "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": true, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["graveyard"]}, "relation": "owner", "sacrifice_source": false, "selection": "choose_one", "tap_source": true}, "event": "activate", "handler_id": "ability.activated.mana.color-set.v1", "schema_version": 6});
        let parsed = parse_ability_activated_mana_color_set_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"handler_id": "put_card_from_hand", "op": "put_card_from_hand", "player": "$controller", "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": ["basic"], "tapped": null, "token": null, "types_all": ["land"], "types_any": [], "zones": ["hand"]}, "schema_version": 6, "tapped": false});
        let parsed = parse_put_card_from_hand_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"card": "$target.0", "handler_id": "sacrifice", "op": "sacrifice", "schema_version": 6, "target_sacrifice_power_version": 1});
        let parsed = parse_sacrifice_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"event": "cast.permission", "handler_id": "ability.static.flash.v1", "permission": {"schema_version": 1, "scope": "this_face", "timing": "instant"}, "schema_version": 6});
        let parsed = parse_ability_static_flash_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn batch_09_parses_specs_41_to_45() {
        let v = json!({"event": "action.permission", "handler_id": "permission.action.mana-any-type-creature.v1", "permission": "mana_any_type_creature", "schema_version": 6});
        let parsed = parse_permission_action_mana_any_type_creature_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.fixed-public-state.v1", "modifier": {"add_abilities": [], "power": 2, "toughness": 2}, "recipient": {"role": "source", "schema_version": 1}, "schema_version": 6, "source_condition": {"amount": 1, "counter_name": null, "fact": "controller_controls_own_commander", "fact_parameter": null, "kind": "public_fact_at_least", "predicate": null, "quantity": null, "schema_version": 4}, "target": {"exclude_source": false, "kind": "source", "predicate": null, "target_controller": null, "types_all": []}});
        let parsed = parse_continuous_characteristics_fixed_public_state_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"handler_id": "next_spell_uncounterable", "op": "next_spell_uncounterable", "player": "$controller", "schema_version": 6, "scope": "creature"});
        let parsed = parse_next_spell_uncounterable_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"event": "life.change", "handler_id": "replacement.life.gain.to_loss.opponent.v1", "schema_version": 6});
        let parsed = parse_replacement_life_gain_to_loss_opponent_v1_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
        let v = json!({"card": {"kind": "source_attachment", "relation": "enchanted_object", "required_card_type": "creature", "schema_version": 1}, "handler_id": "shuffle_into_library", "op": "shuffle_into_library", "schema_version": 6});
        let parsed = parse_shuffle_into_library_spec(6, &v).expect("valid v6 spec");
        let _ = parsed;
    }

    #[test]
    fn rejects_pre_v6_unknown_keys_and_invalid_envelopes() {
        let valid = json!({"card": "$target.0", "handler_id": "exile_permanent", "op": "exile_permanent", "schema_version": 6});
        assert!(parse_exile_permanent_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_exile_permanent_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"creature": "$target.0", "equipment": "$source.zone_object", "handler_id": "attach", "op": "attach", "reason": "Equip", "schema_version": 6});
        assert!(parse_attach_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_attach_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"field": "types", "handler_id": "contains_any", "op": "contains_any", "schema_version": 6, "value": ["creature", "artifact"]});
        assert!(parse_contains_any_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_contains_any_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"event": "mana.step.retention", "handler_id": "rule.mana.step-color-retention.v1", "mode": "all_players_keep_mana", "schema_version": 6});
        assert!(parse_rule_mana_step_color_retention_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_rule_mana_step_color_retention_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"condition": {"exclude_source": false, "predicate": {"colorless": null, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "state_predicate": {"attacking": null, "blocking": null, "counter_name": null, "enchanted": null, "entered_this_turn": false, "equipped": null, "minimum_counter_count": null, "modified": true, "monstrous": null, "tapped": null}, "subtypes_all": [], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]}, "target_controller": "source_controller"}, "event": "characteristics.evaluate", "handler_id": "continuous.ability.fixed-query-grant.v1", "modifier": {"add_abilities": [], "add_ability_fragments": [{"kind": "defender_attack_permission", "value": {"schema_version": 1}}]}, "schema_version": 6});
        assert!(parse_continuous_ability_fixed_query_grant_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_continuous_ability_fixed_query_grant_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"card": "$source.zone_object", "handler_id": "regenerate", "op": "regenerate", "schema_version": 6});
        assert!(parse_regenerate_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_regenerate_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"count": 2, "duration": "until_end_of_next_turn", "handler_id": "exile_fixed_library_tops_and_cast", "op": "exile_fixed_library_tops_and_cast", "player": "$controller", "schema_version": 6, "scope": "controller_chosen_impulse"});
        assert!(parse_exile_fixed_library_tops_and_cast_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_exile_fixed_library_tops_and_cast_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"event": "cast.cost.modify", "handler_id": "modification.cast-cost.fixed-query.v1", "modifier": {"affected_controller": "source_controller", "cast_origin_zones": [], "excluded_cast_origin_zones": [], "mana_adjustment": {"B": 1}, "maximum_mana_value": null, "minimum_mana_value": null, "multiplier": null, "ordinal": "any", "predicates_any": [{"colors_all": ["B"], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": []}], "schema_version": 2, "turn_relation": "any"}, "schema_version": 6});
        assert!(parse_modification_cast_cost_fixed_query_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_modification_cast_cost_fixed_query_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"event": "cast.cost", "handler_id": "casting.lifecycle.fixed-public.v1", "lifecycle": {"ability_id": "ab3", "cost_text": "{1}{W}", "kind": "warp", "line_index": 2, "mana_cost": {"B": 0, "C": 0, "G": 0, "GENERIC": 1, "R": 0, "U": 0, "W": 1}, "oracle_line": "Warp {1}{W} (You may cast this card from your hand for its warp cost. Exile this creature at the beginning of the next end step, then you may cast it from exile on a later turn.)", "schema_version": 1}, "requires_complete_card_program": true, "schema_version": 6});
        assert!(parse_casting_lifecycle_fixed_public_v1_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_casting_lifecycle_fixed_public_v1_spec(6, &extra).is_err(), "unknown key must fail");
        let valid = json!({"handler_id": "set_colors", "op": "set_colors", "schema_version": 6, "values": ["W"]});
        assert!(parse_set_colors_spec(5, &valid).is_err(), "pre-v6 must fail");
        let mut extra = valid.clone();
        extra.as_object_mut().unwrap().insert("unexpected_extra_key".to_string(), json!(true));
        assert!(parse_set_colors_spec(6, &extra).is_err(), "unknown key must fail");
        let first = json!({"card": "$target.0", "handler_id": "exile_permanent", "op": "exile_permanent", "schema_version": 6});
        let mut bad_hid = first.clone();
        bad_hid.as_object_mut().unwrap().insert("handler_id".to_string(), json!("wrong.handler.id"));
        assert!(parse_exile_permanent_spec(6, &bad_hid).is_err());
        assert!(parse_exile_permanent_spec(6, &json!([])).is_err());
    }
}
