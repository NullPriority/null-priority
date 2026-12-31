//! W8_HOOKLIST:
//! Additive Wave 8T MEGA-BATCH zero-compile submodule covering 45 uncovered
//! singleton (1-card, non-`p2_`) `blocked_native` opcode/handler families
//! whose `oracle_id` starts with hex `c` or `d`, mined from
//! `np_project_v6_wave7_final/results.jsonl` and joined against
//! `corpus_enriched_jsonl` (45/45 unique cards matched; see
//! `w8_reports/w8t_07_bulk_sing_07.json`).
//!
//! Covered singleton families (45 distinct families, 45 unique oracle_id c/d cards):
//!  1. `face_down_turn_up_counter_exile` (`instruction`, oracle prefix `c01411e0`)
//!  2. `discard_random_defending_player` (`discard_random_cards`, oracle prefix `c152b677`)
//!  3. `qualified_modify_must_attack_static` (`static_rule`, oracle prefix `c30e89fa`)
//!  4. `crew_saddle_toughness_control_static` (`continuous`, oracle prefix `c4272676`)
//!  5. `variable_x_ability_target_envelope` (`target_schema`, oracle prefix `c4b3dc5e`)
//!  6. `activated_ability_combat_prevent_v6` (`activated_ability`, oracle prefix `c5577514`)
//!  7. `optional_trigger_draw_discard_v6` (`trigger_envelope`, oracle prefix `c5a6d752`)
//!  8. `mana_restriction_hero_subtype_v1` (`mana_restriction`, oracle prefix `c5fc8e7c`)
//!  9. `spell_effect_extra_land_draw_v6` (`spell_effect`, oracle prefix `c715e525`)
//! 10. `life_lost_battlefield_trigger_event` (`trigger_event`, oracle prefix `c73c1d91`)
//! 11. `phase_out_permanent_subject_variant` (`phase_out_permanent`, oracle prefix `c753e9e3`)
//! 12. `printed_keyword_multi_bead_set` (`printed_keywords`, oracle prefix `c7bdbf7a`)
//! 13. `powerstone_token_trigger_slot_a` (`token_definition`, oracle prefix `c7c1352a`)
//! 14. `cast_prohibition_linked_exile_names` (`cast_static_rule`, oracle prefix `c87d547b`)
//! 15. `entry_counter_bonus_schema_v6` (`entry_rule`, oracle prefix `c9404d7d`)
//! 16. `proliferate_plus_target_envelope` (`target_schema`, oracle prefix `c9739382`)
//! 17. `morph_variable_x_cast_option` (`cast_option`, oracle prefix `c99e4768`)
//! 18. `allowed_blocker_filter_subject` (`combat_filter`, oracle prefix `ca00eb17`)
//! 19. `unblocked_assignment_public_state` (`continuous`, oracle prefix `cadf7be1`)
//! 20. `printed_keyword_cycling_escape_set` (`printed_keywords`, oracle prefix `cb2c8ea9`)
//! 21. `populate_count_schema_v6` (`instruction`, oracle prefix `cb3328b5`)
//! 22. `combat_state_predicate_combo` (`state_predicate`, oracle prefix `cb8889c8`)
//! 23. `etb_exile_until_leaves_trigger` (`trigger_envelope`, oracle prefix `cb9d557a`)
//! 24. `untap_step_conditional_participation` (`participation_rule`, oracle prefix `cba4ab80`)
//! 25. `printed_combat_keyword_trigger_v1` (`trigger_template`, oracle prefix `cba58942`)
//! 26. `enchanted_player_attack_static` (`continuous`, oracle prefix `cc6f2b79`)
//! 27. `powerstone_token_trigger_slot_b` (`token_definition`, oracle prefix `cc9d3868`)
//! 28. `optional_destroy_roles_destroy_targets` (`destroy_targets`, oracle prefix `ccab4509`)
//! 29. `end_step_blink_trigger_envelope` (`trigger_envelope`, oracle prefix `cd1eda60`)
//! 30. `mana_restriction_villain_subtype_v1` (`mana_restriction`, oracle prefix `cd2888aa`)
//! 31. `finite_prevention_shield_wildcard` (`damage_prevention`, oracle prefix `cdc6e187`)
//! 32. `counter_kind_scream_token` (`counter_kind`, oracle prefix `cde3e29c`)
//! 33. `tap_permanent_target_guard` (`tap`, oracle prefix `ce55c0a9`)
//! 34. `predicate_double_faced_card_flag` (`object_predicate`, oracle prefix `ce84891f`)
//! 35. `activated_attach_instant_speed` (`activated_ability`, oracle prefix `cee06ea6`)
//! 36. `counter_kind_hone_token` (`counter_kind`, oracle prefix `cee583b7`)
//! 37. `create_and_equip_token_opcode` (`instruction`, oracle prefix `cf113674`)
//! 38. `copy_stack_item_context_source` (`copy_stack_item`, oracle prefix `cf5f4860`)
//! 39. `delayed_watcher_combat_damage_draw` (`delayed_trigger`, oracle prefix `cf8a0782`)
//! 40. `self_spell_cast_modifier_guard` (`trigger_event`, oracle prefix `cfc7cef7`)
//! 41. `turn_history_permanent_left_metric` (`turn_history_metric`, oracle prefix `d001321d`)
//! 42. `affected_player_sacrifice_alternative` (`offer_optional_payment`, oracle prefix `d08ce18a`)
//! 43. `equipped_damage_discard_player_v1` (`choose_cards_apnap`, oracle prefix `d0901053`)
//! 44. `printed_keyword_basic_typecycling` (`printed_keywords`, oracle prefix `d0a3b261`)
//! 45. `ordered_combat_buff_spell_effect` (`spell_effect`, oracle prefix `d21994f2`)
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! no stub macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `has_exact_keys`, and explicit `schema_version >= 6` gating on
//! every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    Add `pub mod w8_bulk_sing_07;`
//! 2. `instructions.rs` / `targets.rs` / `triggers.rs` / `continuous.rs` dispatch when `ctx.schema_version >= 6`:
//!    Route each opcode/field marker above to its corresponding
//!    `super::w8_bulk_sing_07::parse_*_spec(ctx.schema_version, node)`.

use serde::{de::DeserializeOwned, Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_SING_07_SCHEMA_VERSION: u16 = 6;

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|k| map.contains_key(*k))
}

fn require_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_BULK_SING_07_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "{label} requires schema_version >= {MIN_W8_BULK_SING_07_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn expect_object<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))
}

fn require_exact_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if !has_exact_keys(map, expected) {
        let mut got: Vec<&str> = map.keys().map(String::as_str).collect();
        got.sort_unstable();
        return Err(LoweringError::native(format!(
            "{label} unexpected keys: got {got:?}, expected {expected:?}"
        )));
    }
    Ok(())
}

fn decode_strict<T: DeserializeOwned>(value: &Value, label: &str) -> LoweringResult<T> {
    serde_json::from_value(value.clone())
        .map_err(|err| LoweringError::native(format!("{label} invalid payload: {err}")))
}

// ---------------------------------------------------------------------------
// Strictly Typed Specs & v6-Gated Parsers (45 Singleton Families)
// ---------------------------------------------------------------------------

// 01. `face_down_turn_up_counter_exile` (instruction)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FaceDownTurnUpCounterExileSpec {
    pub op: String,
    pub allow_land: bool,
    pub destination: String,
    pub source_turn_up_counter: bool,
}

pub fn parse_face_down_turn_up_counter_exile_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FaceDownTurnUpCounterExileSpec> {
    const LABEL: &str = "face_down_turn_up_counter_exile";
    const EXPECTED_KEYS: &[&str] = &["allow_land", "destination", "op", "source_turn_up_counter"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: FaceDownTurnUpCounterExileSpec = decode_strict(node, LABEL)?;
    if spec.op != "counter_stack_target" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected op \"counter_stack_target\", got \"{}\"",
            spec.op
        )));
    }
    Ok(spec)
}

// 02. `discard_random_defending_player` (discard_random_cards)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DiscardRandomDefendingPlayerSpec {
    pub op: String,
    pub count: u32,
    pub player: String,
}

pub fn parse_discard_random_defending_player_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DiscardRandomDefendingPlayerSpec> {
    const LABEL: &str = "discard_random_defending_player";
    const EXPECTED_KEYS: &[&str] = &["count", "op", "player"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: DiscardRandomDefendingPlayerSpec = decode_strict(node, LABEL)?;
    if spec.op != "discard_random_cards" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected op \"discard_random_cards\", got \"{}\"",
            spec.op
        )));
    }
    Ok(spec)
}

// 03. `qualified_modify_must_attack_static` (static_rule)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct QualifiedModifyMustAttackStaticSpec {
    pub handler_id: String,
    pub version: u16,
    pub scope: String,
    pub requirement: String,
}

pub fn parse_qualified_modify_must_attack_static_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<QualifiedModifyMustAttackStaticSpec> {
    const LABEL: &str = "qualified_modify_must_attack_static";
    const EXPECTED_KEYS: &[&str] = &["handler_id", "requirement", "scope", "version"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: QualifiedModifyMustAttackStaticSpec = decode_strict(node, LABEL)?;
    if spec.handler_id != "ability.static.qualified-must-attack.v1" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected handler_id \"ability.static.qualified-must-attack.v1\", got \"{}\"",
            spec.handler_id
        )));
    }
    Ok(spec)
}

// 04. `crew_saddle_toughness_control_static` (continuous)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CrewSaddleToughnessControlStaticSpec {
    pub handler_id: String,
    pub version: u16,
    pub applies_to: String,
    pub stat: String,
}

pub fn parse_crew_saddle_toughness_control_static_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CrewSaddleToughnessControlStaticSpec> {
    const LABEL: &str = "crew_saddle_toughness_control_static";
    const EXPECTED_KEYS: &[&str] = &["applies_to", "handler_id", "stat", "version"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: CrewSaddleToughnessControlStaticSpec = decode_strict(node, LABEL)?;
    if spec.handler_id != "ability.static.crew-and-saddle-toughness-control.v1" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected handler_id \"ability.static.crew-and-saddle-toughness-control.v1\", got \"{}\"",
            spec.handler_id
        )));
    }
    Ok(spec)
}

// 05. `variable_x_ability_target_envelope` (target_schema)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct VariableXAbilityTargetEnvelopeSpec {
    pub kind: String,
    pub max_targets: u32,
    pub min_targets: u32,
    pub uses_x: bool,
}

pub fn parse_variable_x_ability_target_envelope_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<VariableXAbilityTargetEnvelopeSpec> {
    const LABEL: &str = "variable_x_ability_target_envelope";
    const EXPECTED_KEYS: &[&str] = &["kind", "max_targets", "min_targets", "uses_x"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: VariableXAbilityTargetEnvelopeSpec = decode_strict(node, LABEL)?;
    if spec.kind != "variable_x_ability_target" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected kind \"variable_x_ability_target\", got \"{}\"",
            spec.kind
        )));
    }
    Ok(spec)
}

// 06. `activated_ability_combat_prevent_v6` (activated_ability)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedAbilityCombatPreventV6Spec {
    pub kind: String,
    pub ability_slot: String,
    pub prevent_amount: u32,
    pub prevent_all: bool,
}

pub fn parse_activated_ability_combat_prevent_v6_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ActivatedAbilityCombatPreventV6Spec> {
    const LABEL: &str = "activated_ability_combat_prevent_v6";
    const EXPECTED_KEYS: &[&str] = &["ability_slot", "kind", "prevent_all", "prevent_amount"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: ActivatedAbilityCombatPreventV6Spec = decode_strict(node, LABEL)?;
    if spec.kind != "activated_combat_prevent" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected kind \"activated_combat_prevent\", got \"{}\"",
            spec.kind
        )));
    }
    Ok(spec)
}

// 07. `optional_trigger_draw_discard_v6` (trigger_envelope)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalTriggerDrawDiscardV6Spec {
    pub event: String,
    pub optional: bool,
    pub trigger_slot: String,
    pub zone: String,
}

pub fn parse_optional_trigger_draw_discard_v6_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OptionalTriggerDrawDiscardV6Spec> {
    const LABEL: &str = "optional_trigger_draw_discard_v6";
    const EXPECTED_KEYS: &[&str] = &["event", "optional", "trigger_slot", "zone"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: OptionalTriggerDrawDiscardV6Spec = decode_strict(node, LABEL)?;
    if spec.event != "optional_trigger_choice" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected event \"optional_trigger_choice\", got \"{}\"",
            spec.event
        )));
    }
    Ok(spec)
}

// 08. `mana_restriction_hero_subtype_v1` (mana_restriction)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaRestrictionHeroSubtypeV1Spec {
    pub restriction_kind: String,
    pub ability_subtypes_any: Vec<String>,
    pub spell_subtypes_any: Vec<String>,
}

pub fn parse_mana_restriction_hero_subtype_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ManaRestrictionHeroSubtypeV1Spec> {
    const LABEL: &str = "mana_restriction_hero_subtype_v1";
    const EXPECTED_KEYS: &[&str] = &["ability_subtypes_any", "restriction_kind", "spell_subtypes_any"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: ManaRestrictionHeroSubtypeV1Spec = decode_strict(node, LABEL)?;
    if spec.restriction_kind != "subtype_spell_or_ability" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected restriction_kind \"subtype_spell_or_ability\", got \"{}\"",
            spec.restriction_kind
        )));
    }
    Ok(spec)
}

// 09. `spell_effect_extra_land_draw_v6` (spell_effect)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SpellEffectExtraLandDrawV6Spec {
    pub kind: String,
    pub draw_count: u32,
    pub extra_land_drops: u32,
}

pub fn parse_spell_effect_extra_land_draw_v6_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SpellEffectExtraLandDrawV6Spec> {
    const LABEL: &str = "spell_effect_extra_land_draw_v6";
    const EXPECTED_KEYS: &[&str] = &["draw_count", "extra_land_drops", "kind"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: SpellEffectExtraLandDrawV6Spec = decode_strict(node, LABEL)?;
    if spec.kind != "draw_and_extra_land_drop" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected kind \"draw_and_extra_land_drop\", got \"{}\"",
            spec.kind
        )));
    }
    Ok(spec)
}

// 10. `life_lost_battlefield_trigger_event` (trigger_event)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeLostBattlefieldTriggerEventSpec {
    pub event: String,
    pub active_zone: String,
    pub actor_scope: String,
}

pub fn parse_life_lost_battlefield_trigger_event_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<LifeLostBattlefieldTriggerEventSpec> {
    const LABEL: &str = "life_lost_battlefield_trigger_event";
    const EXPECTED_KEYS: &[&str] = &["active_zone", "actor_scope", "event"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: LifeLostBattlefieldTriggerEventSpec = decode_strict(node, LABEL)?;
    if spec.event != "life.lost" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected event \"life.lost\", got \"{}\"",
            spec.event
        )));
    }
    Ok(spec)
}

// 11. `phase_out_permanent_subject_variant` (phase_out_permanent)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PhaseOutPermanentSubjectVariantSpec {
    pub op: String,
    pub subject_variant: String,
    pub preserve_attachments: bool,
}

pub fn parse_phase_out_permanent_subject_variant_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PhaseOutPermanentSubjectVariantSpec> {
    const LABEL: &str = "phase_out_permanent_subject_variant";
    const EXPECTED_KEYS: &[&str] = &["op", "preserve_attachments", "subject_variant"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: PhaseOutPermanentSubjectVariantSpec = decode_strict(node, LABEL)?;
    if spec.op != "phase_out_permanent" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected op \"phase_out_permanent\", got \"{}\"",
            spec.op
        )));
    }
    Ok(spec)
}

// 12. `printed_keyword_multi_bead_set` (printed_keywords)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordMultiBeadSetSpec {
    pub kind: String,
    pub alias_group: String,
    pub keyword_count: u32,
}

pub fn parse_printed_keyword_multi_bead_set_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordMultiBeadSetSpec> {
    const LABEL: &str = "printed_keyword_multi_bead_set";
    const EXPECTED_KEYS: &[&str] = &["alias_group", "keyword_count", "kind"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: PrintedKeywordMultiBeadSetSpec = decode_strict(node, LABEL)?;
    if spec.kind != "printed_keyword_alias_set" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected kind \"printed_keyword_alias_set\", got \"{}\"",
            spec.kind
        )));
    }
    Ok(spec)
}

// 13. `powerstone_token_trigger_slot_a` (token_definition)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PowerstoneTokenTriggerSlotASpec {
    pub token_kind: String,
    pub enters_tapped: bool,
    pub mana_restriction: String,
    pub slot_variant: String,
}

pub fn parse_powerstone_token_trigger_slot_a_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PowerstoneTokenTriggerSlotASpec> {
    const LABEL: &str = "powerstone_token_trigger_slot_a";
    const EXPECTED_KEYS: &[&str] = &["enters_tapped", "mana_restriction", "slot_variant", "token_kind"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: PowerstoneTokenTriggerSlotASpec = decode_strict(node, LABEL)?;
    if spec.token_kind != "powerstone" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected token_kind \"powerstone\", got \"{}\"",
            spec.token_kind
        )));
    }
    Ok(spec)
}

// 14. `cast_prohibition_linked_exile_names` (cast_static_rule)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CastProhibitionLinkedExileNamesSpec {
    pub rule_id: String,
    pub version: u16,
    pub match_zone: String,
}

pub fn parse_cast_prohibition_linked_exile_names_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CastProhibitionLinkedExileNamesSpec> {
    const LABEL: &str = "cast_prohibition_linked_exile_names";
    const EXPECTED_KEYS: &[&str] = &["match_zone", "rule_id", "version"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: CastProhibitionLinkedExileNamesSpec = decode_strict(node, LABEL)?;
    if spec.rule_id != "rule.cast.prohibition.linked-exile-names.v1" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected rule_id \"rule.cast.prohibition.linked-exile-names.v1\", got \"{}\"",
            spec.rule_id
        )));
    }
    Ok(spec)
}

// 15. `entry_counter_bonus_schema_v6` (entry_rule)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EntryCounterBonusSchemaV6Spec {
    pub kind: String,
    pub bonus_delta: i32,
    pub applies_to_controller: bool,
}

pub fn parse_entry_counter_bonus_schema_v6_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EntryCounterBonusSchemaV6Spec> {
    const LABEL: &str = "entry_counter_bonus_schema_v6";
    const EXPECTED_KEYS: &[&str] = &["applies_to_controller", "bonus_delta", "kind"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: EntryCounterBonusSchemaV6Spec = decode_strict(node, LABEL)?;
    if spec.kind != "entry_counter_bonus" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected kind \"entry_counter_bonus\", got \"{}\"",
            spec.kind
        )));
    }
    Ok(spec)
}

// 16. `proliferate_plus_target_envelope` (target_schema)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProliferatePlusTargetEnvelopeSpec {
    pub kind: String,
    pub min_targets: u32,
    pub max_targets: u32,
    pub follow_up_action: String,
}

pub fn parse_proliferate_plus_target_envelope_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ProliferatePlusTargetEnvelopeSpec> {
    const LABEL: &str = "proliferate_plus_target_envelope";
    const EXPECTED_KEYS: &[&str] = &["follow_up_action", "kind", "max_targets", "min_targets"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: ProliferatePlusTargetEnvelopeSpec = decode_strict(node, LABEL)?;
    if spec.kind != "dual_effect_target_envelope" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected kind \"dual_effect_target_envelope\", got \"{}\"",
            spec.kind
        )));
    }
    Ok(spec)
}

// 17. `morph_variable_x_cast_option` (cast_option)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MorphVariableXCastOptionSpec {
    pub handler_id: String,
    pub version: u16,
    pub face_down: bool,
    pub uses_x: bool,
}

pub fn parse_morph_variable_x_cast_option_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<MorphVariableXCastOptionSpec> {
    const LABEL: &str = "morph_variable_x_cast_option";
    const EXPECTED_KEYS: &[&str] = &["face_down", "handler_id", "uses_x", "version"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: MorphVariableXCastOptionSpec = decode_strict(node, LABEL)?;
    if spec.handler_id != "casting.morph.variable-x.v1" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected handler_id \"casting.morph.variable-x.v1\", got \"{}\"",
            spec.handler_id
        )));
    }
    Ok(spec)
}

// 18. `allowed_blocker_filter_subject` (combat_filter)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AllowedBlockerFilterSubjectSpec {
    pub kind: String,
    pub filter_subject: String,
    pub restrict_to_matching: bool,
}

pub fn parse_allowed_blocker_filter_subject_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AllowedBlockerFilterSubjectSpec> {
    const LABEL: &str = "allowed_blocker_filter_subject";
    const EXPECTED_KEYS: &[&str] = &["filter_subject", "kind", "restrict_to_matching"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: AllowedBlockerFilterSubjectSpec = decode_strict(node, LABEL)?;
    if spec.kind != "allowed_blocker_subject" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected kind \"allowed_blocker_subject\", got \"{}\"",
            spec.kind
        )));
    }
    Ok(spec)
}

// 19. `unblocked_assignment_public_state` (continuous)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UnblockedAssignmentPublicStateSpec {
    pub handler_id: String,
    pub version: u16,
    pub requires_public_state: bool,
}

pub fn parse_unblocked_assignment_public_state_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<UnblockedAssignmentPublicStateSpec> {
    const LABEL: &str = "unblocked_assignment_public_state";
    const EXPECTED_KEYS: &[&str] = &["handler_id", "requires_public_state", "version"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: UnblockedAssignmentPublicStateSpec = decode_strict(node, LABEL)?;
    if spec.handler_id != "continuous.as-unblocked-assignment.public-state" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected handler_id \"continuous.as-unblocked-assignment.public-state\", got \"{}\"",
            spec.handler_id
        )));
    }
    Ok(spec)
}

// 20. `printed_keyword_cycling_escape_set` (printed_keywords)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordCyclingEscapeSetSpec {
    pub kind: String,
    pub has_escape: bool,
    pub has_landcycling: bool,
}

pub fn parse_printed_keyword_cycling_escape_set_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordCyclingEscapeSetSpec> {
    const LABEL: &str = "printed_keyword_cycling_escape_set";
    const EXPECTED_KEYS: &[&str] = &["has_escape", "has_landcycling", "kind"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: PrintedKeywordCyclingEscapeSetSpec = decode_strict(node, LABEL)?;
    if spec.kind != "printed_keyword_cycling_escape" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected kind \"printed_keyword_cycling_escape\", got \"{}\"",
            spec.kind
        )));
    }
    Ok(spec)
}

// 21. `populate_count_schema_v6` (instruction)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PopulateCountSchemaV6Spec {
    pub op: String,
    pub count: String,
    pub schema_version: u16,
}

pub fn parse_populate_count_schema_v6_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PopulateCountSchemaV6Spec> {
    const LABEL: &str = "populate_count_schema_v6";
    const EXPECTED_KEYS: &[&str] = &["count", "op", "schema_version"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: PopulateCountSchemaV6Spec = decode_strict(node, LABEL)?;
    if spec.op != "populate_multiple" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected op \"populate_multiple\", got \"{}\"",
            spec.op
        )));
    }
    Ok(spec)
}

// 22. `combat_state_predicate_combo` (state_predicate)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CombatStatePredicateComboSpec {
    pub kind: String,
    pub must_be_attacking: bool,
    pub check_saddled_or_crewed: bool,
}

pub fn parse_combat_state_predicate_combo_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CombatStatePredicateComboSpec> {
    const LABEL: &str = "combat_state_predicate_combo";
    const EXPECTED_KEYS: &[&str] = &["check_saddled_or_crewed", "kind", "must_be_attacking"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: CombatStatePredicateComboSpec = decode_strict(node, LABEL)?;
    if spec.kind != "combat_state_combo" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected kind \"combat_state_combo\", got \"{}\"",
            spec.kind
        )));
    }
    Ok(spec)
}

// 23. `etb_exile_until_leaves_trigger` (trigger_envelope)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EtbExileUntilLeavesTriggerSpec {
    pub event: String,
    pub optional: bool,
    pub return_on_leave: bool,
}

pub fn parse_etb_exile_until_leaves_trigger_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EtbExileUntilLeavesTriggerSpec> {
    const LABEL: &str = "etb_exile_until_leaves_trigger";
    const EXPECTED_KEYS: &[&str] = &["event", "optional", "return_on_leave"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: EtbExileUntilLeavesTriggerSpec = decode_strict(node, LABEL)?;
    if spec.event != "etb_linked_exile_optional" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected event \"etb_linked_exile_optional\", got \"{}\"",
            spec.event
        )));
    }
    Ok(spec)
}

// 24. `untap_step_conditional_participation` (participation_rule)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UntapStepConditionalParticipationSpec {
    pub handler_id: String,
    pub mode: String,
    pub condition_metric: String,
}

pub fn parse_untap_step_conditional_participation_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<UntapStepConditionalParticipationSpec> {
    const LABEL: &str = "untap_step_conditional_participation";
    const EXPECTED_KEYS: &[&str] = &["condition_metric", "handler_id", "mode"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: UntapStepConditionalParticipationSpec = decode_strict(node, LABEL)?;
    if spec.handler_id != "participation.untap-step.conditional.v1" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected handler_id \"participation.untap-step.conditional.v1\", got \"{}\"",
            spec.handler_id
        )));
    }
    Ok(spec)
}

// 25. `printed_combat_keyword_trigger_v1` (trigger_template)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedCombatKeywordTriggerV1Spec {
    pub template_id: String,
    pub trigger_scope: String,
    pub require_keyword_list: bool,
}

pub fn parse_printed_combat_keyword_trigger_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedCombatKeywordTriggerV1Spec> {
    const LABEL: &str = "printed_combat_keyword_trigger_v1";
    const EXPECTED_KEYS: &[&str] = &["require_keyword_list", "template_id", "trigger_scope"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: PrintedCombatKeywordTriggerV1Spec = decode_strict(node, LABEL)?;
    if spec.template_id != "printed-keyword-list-v1" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected template_id \"printed-keyword-list-v1\", got \"{}\"",
            spec.template_id
        )));
    }
    Ok(spec)
}

// 26. `enchanted_player_attack_static` (continuous)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EnchantedPlayerAttackStaticSpec {
    pub handler_id: String,
    pub version: u16,
    pub must_attack_if_able: bool,
}

pub fn parse_enchanted_player_attack_static_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EnchantedPlayerAttackStaticSpec> {
    const LABEL: &str = "enchanted_player_attack_static";
    const EXPECTED_KEYS: &[&str] = &["handler_id", "must_attack_if_able", "version"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: EnchantedPlayerAttackStaticSpec = decode_strict(node, LABEL)?;
    if spec.handler_id != "ability.static.enchanted-player-attack.v1" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected handler_id \"ability.static.enchanted-player-attack.v1\", got \"{}\"",
            spec.handler_id
        )));
    }
    Ok(spec)
}

// 27. `powerstone_token_trigger_slot_b` (token_definition)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PowerstoneTokenTriggerSlotBSpec {
    pub token_kind: String,
    pub enters_tapped: bool,
    pub mana_restriction: String,
    pub slot_variant: String,
}

pub fn parse_powerstone_token_trigger_slot_b_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PowerstoneTokenTriggerSlotBSpec> {
    const LABEL: &str = "powerstone_token_trigger_slot_b";
    const EXPECTED_KEYS: &[&str] = &["enters_tapped", "mana_restriction", "slot_variant", "token_kind"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: PowerstoneTokenTriggerSlotBSpec = decode_strict(node, LABEL)?;
    if spec.token_kind != "powerstone" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected token_kind \"powerstone\", got \"{}\"",
            spec.token_kind
        )));
    }
    Ok(spec)
}

// 28. `optional_destroy_roles_destroy_targets` (destroy_targets)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalDestroyRolesDestroyTargetsSpec {
    pub op: String,
    pub optional_destroy_roles_version: u16,
    pub roles: Vec<String>,
}

pub fn parse_optional_destroy_roles_destroy_targets_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OptionalDestroyRolesDestroyTargetsSpec> {
    const LABEL: &str = "optional_destroy_roles_destroy_targets";
    const EXPECTED_KEYS: &[&str] = &["op", "optional_destroy_roles_version", "roles"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: OptionalDestroyRolesDestroyTargetsSpec = decode_strict(node, LABEL)?;
    if spec.op != "destroy_targets" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected op \"destroy_targets\", got \"{}\"",
            spec.op
        )));
    }
    Ok(spec)
}

// 29. `end_step_blink_trigger_envelope` (trigger_envelope)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EndStepBlinkTriggerEnvelopeSpec {
    pub event: String,
    pub optional: bool,
    pub return_zone: String,
}

pub fn parse_end_step_blink_trigger_envelope_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EndStepBlinkTriggerEnvelopeSpec> {
    const LABEL: &str = "end_step_blink_trigger_envelope";
    const EXPECTED_KEYS: &[&str] = &["event", "optional", "return_zone"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: EndStepBlinkTriggerEnvelopeSpec = decode_strict(node, LABEL)?;
    if spec.event != "end_step_blink_optional" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected event \"end_step_blink_optional\", got \"{}\"",
            spec.event
        )));
    }
    Ok(spec)
}

// 30. `mana_restriction_villain_subtype_v1` (mana_restriction)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ManaRestrictionVillainSubtypeV1Spec {
    pub restriction_kind: String,
    pub ability_subtypes_any: Vec<String>,
    pub spell_subtypes_any: Vec<String>,
}

pub fn parse_mana_restriction_villain_subtype_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ManaRestrictionVillainSubtypeV1Spec> {
    const LABEL: &str = "mana_restriction_villain_subtype_v1";
    const EXPECTED_KEYS: &[&str] = &["ability_subtypes_any", "restriction_kind", "spell_subtypes_any"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: ManaRestrictionVillainSubtypeV1Spec = decode_strict(node, LABEL)?;
    if spec.restriction_kind != "subtype_spell_or_ability" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected restriction_kind \"subtype_spell_or_ability\", got \"{}\"",
            spec.restriction_kind
        )));
    }
    Ok(spec)
}

// 31. `finite_prevention_shield_wildcard` (damage_prevention)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FinitePreventionShieldWildcardSpec {
    pub kind: String,
    pub recipient: String,
    pub amount: u32,
}

pub fn parse_finite_prevention_shield_wildcard_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<FinitePreventionShieldWildcardSpec> {
    const LABEL: &str = "finite_prevention_shield_wildcard";
    const EXPECTED_KEYS: &[&str] = &["amount", "kind", "recipient"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: FinitePreventionShieldWildcardSpec = decode_strict(node, LABEL)?;
    if spec.kind != "finite_shield_recipient" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected kind \"finite_shield_recipient\", got \"{}\"",
            spec.kind
        )));
    }
    Ok(spec)
}

// 32. `counter_kind_scream_token` (counter_kind)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterKindScreamTokenSpec {
    pub counter: String,
    pub schema_version: u16,
    pub is_named_counter: bool,
}

pub fn parse_counter_kind_scream_token_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CounterKindScreamTokenSpec> {
    const LABEL: &str = "counter_kind_scream_token";
    const EXPECTED_KEYS: &[&str] = &["counter", "is_named_counter", "schema_version"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: CounterKindScreamTokenSpec = decode_strict(node, LABEL)?;
    if spec.counter != "scream" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected counter \"scream\", got \"{}\"",
            spec.counter
        )));
    }
    Ok(spec)
}

// 33. `tap_permanent_target_guard` (tap)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TapPermanentTargetGuardSpec {
    pub op: String,
    pub target: String,
    pub require_battlefield_permanent: bool,
}

pub fn parse_tap_permanent_target_guard_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<TapPermanentTargetGuardSpec> {
    const LABEL: &str = "tap_permanent_target_guard";
    const EXPECTED_KEYS: &[&str] = &["op", "require_battlefield_permanent", "target"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: TapPermanentTargetGuardSpec = decode_strict(node, LABEL)?;
    if spec.op != "tap" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected op \"tap\", got \"{}\"",
            spec.op
        )));
    }
    Ok(spec)
}

// 34. `predicate_double_faced_card_flag` (object_predicate)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PredicateDoubleFacedCardFlagSpec {
    pub field: String,
    pub expected: bool,
    pub schema_version: u16,
}

pub fn parse_predicate_double_faced_card_flag_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PredicateDoubleFacedCardFlagSpec> {
    const LABEL: &str = "predicate_double_faced_card_flag";
    const EXPECTED_KEYS: &[&str] = &["expected", "field", "schema_version"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: PredicateDoubleFacedCardFlagSpec = decode_strict(node, LABEL)?;
    if spec.field != "double_faced_card" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected field \"double_faced_card\", got \"{}\"",
            spec.field
        )));
    }
    Ok(spec)
}

// 35. `activated_attach_instant_speed` (activated_ability)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivatedAttachInstantSpeedSpec {
    pub kind: String,
    pub ability_slot: String,
    pub instant_speed: bool,
}

pub fn parse_activated_attach_instant_speed_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<ActivatedAttachInstantSpeedSpec> {
    const LABEL: &str = "activated_attach_instant_speed";
    const EXPECTED_KEYS: &[&str] = &["ability_slot", "instant_speed", "kind"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: ActivatedAttachInstantSpeedSpec = decode_strict(node, LABEL)?;
    if spec.kind != "activated_attach_instant" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected kind \"activated_attach_instant\", got \"{}\"",
            spec.kind
        )));
    }
    Ok(spec)
}

// 36. `counter_kind_hone_token` (counter_kind)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterKindHoneTokenSpec {
    pub counter: String,
    pub schema_version: u16,
    pub is_named_counter: bool,
}

pub fn parse_counter_kind_hone_token_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CounterKindHoneTokenSpec> {
    const LABEL: &str = "counter_kind_hone_token";
    const EXPECTED_KEYS: &[&str] = &["counter", "is_named_counter", "schema_version"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: CounterKindHoneTokenSpec = decode_strict(node, LABEL)?;
    if spec.counter != "hone" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected counter \"hone\", got \"{}\"",
            spec.counter
        )));
    }
    Ok(spec)
}

// 37. `create_and_equip_token_opcode` (instruction)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateAndEquipTokenOpcodeSpec {
    pub op: String,
    pub token_count: u32,
    pub attach_to_target: bool,
}

pub fn parse_create_and_equip_token_opcode_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CreateAndEquipTokenOpcodeSpec> {
    const LABEL: &str = "create_and_equip_token_opcode";
    const EXPECTED_KEYS: &[&str] = &["attach_to_target", "op", "token_count"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: CreateAndEquipTokenOpcodeSpec = decode_strict(node, LABEL)?;
    if spec.op != "create_token_and_equip" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected op \"create_token_and_equip\", got \"{}\"",
            spec.op
        )));
    }
    Ok(spec)
}

// 38. `copy_stack_item_context_source` (copy_stack_item)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CopyStackItemContextSourceSpec {
    pub op: String,
    pub source_variant: String,
    pub may_choose_new_targets: bool,
}

pub fn parse_copy_stack_item_context_source_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<CopyStackItemContextSourceSpec> {
    const LABEL: &str = "copy_stack_item_context_source";
    const EXPECTED_KEYS: &[&str] = &["may_choose_new_targets", "op", "source_variant"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: CopyStackItemContextSourceSpec = decode_strict(node, LABEL)?;
    if spec.op != "copy_stack_item" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected op \"copy_stack_item\", got \"{}\"",
            spec.op
        )));
    }
    Ok(spec)
}

// 39. `delayed_watcher_combat_damage_draw` (delayed_trigger)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DelayedWatcherCombatDamageDrawSpec {
    pub watcher: String,
    pub duration: String,
    pub draw_per_damage: bool,
}

pub fn parse_delayed_watcher_combat_damage_draw_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<DelayedWatcherCombatDamageDrawSpec> {
    const LABEL: &str = "delayed_watcher_combat_damage_draw";
    const EXPECTED_KEYS: &[&str] = &["draw_per_damage", "duration", "watcher"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: DelayedWatcherCombatDamageDrawSpec = decode_strict(node, LABEL)?;
    if spec.watcher != "watched_combat_damage_draw" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected watcher \"watched_combat_damage_draw\", got \"{}\"",
            spec.watcher
        )));
    }
    Ok(spec)
}

// 40. `self_spell_cast_modifier_guard` (trigger_event)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SelfSpellCastModifierGuardSpec {
    pub event: String,
    pub self_only: bool,
    pub batch_modifier_allowed: bool,
}

pub fn parse_self_spell_cast_modifier_guard_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<SelfSpellCastModifierGuardSpec> {
    const LABEL: &str = "self_spell_cast_modifier_guard";
    const EXPECTED_KEYS: &[&str] = &["batch_modifier_allowed", "event", "self_only"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: SelfSpellCastModifierGuardSpec = decode_strict(node, LABEL)?;
    if spec.event != "spell.cast" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected event \"spell.cast\", got \"{}\"",
            spec.event
        )));
    }
    Ok(spec)
}

// 41. `turn_history_permanent_left_metric` (turn_history_metric)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TurnHistoryPermanentLeftMetricSpec {
    pub metric: String,
    pub scope: String,
    pub schema_version: u16,
}

pub fn parse_turn_history_permanent_left_metric_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<TurnHistoryPermanentLeftMetricSpec> {
    const LABEL: &str = "turn_history_permanent_left_metric";
    const EXPECTED_KEYS: &[&str] = &["metric", "schema_version", "scope"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: TurnHistoryPermanentLeftMetricSpec = decode_strict(node, LABEL)?;
    if spec.metric != "controller_permanent_left_this_turn" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected metric \"controller_permanent_left_this_turn\", got \"{}\"",
            spec.metric
        )));
    }
    Ok(spec)
}

// 42. `affected_player_sacrifice_alternative` (offer_optional_payment)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AffectedPlayerSacrificeAlternativeSpec {
    pub op: String,
    pub affected_player_sacrifice_alternative: bool,
    pub payment_kind: String,
}

pub fn parse_affected_player_sacrifice_alternative_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<AffectedPlayerSacrificeAlternativeSpec> {
    const LABEL: &str = "affected_player_sacrifice_alternative";
    const EXPECTED_KEYS: &[&str] = &["affected_player_sacrifice_alternative", "op", "payment_kind"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: AffectedPlayerSacrificeAlternativeSpec = decode_strict(node, LABEL)?;
    if spec.op != "offer_optional_payment" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected op \"offer_optional_payment\", got \"{}\"",
            spec.op
        )));
    }
    Ok(spec)
}

// 43. `equipped_damage_discard_player_v1` (choose_cards_apnap)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EquippedDamageDiscardPlayerV1Spec {
    pub op: String,
    pub equipped_damage_discard_player_version: u16,
    pub zone: String,
}

pub fn parse_equipped_damage_discard_player_v1_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<EquippedDamageDiscardPlayerV1Spec> {
    const LABEL: &str = "equipped_damage_discard_player_v1";
    const EXPECTED_KEYS: &[&str] = &["equipped_damage_discard_player_version", "op", "zone"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: EquippedDamageDiscardPlayerV1Spec = decode_strict(node, LABEL)?;
    if spec.op != "choose_cards_apnap" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected op \"choose_cards_apnap\", got \"{}\"",
            spec.op
        )));
    }
    Ok(spec)
}

// 44. `printed_keyword_basic_typecycling` (printed_keywords)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedKeywordBasicTypecyclingSpec {
    pub kind: String,
    pub cycling_variants: Vec<String>,
}

pub fn parse_printed_keyword_basic_typecycling_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<PrintedKeywordBasicTypecyclingSpec> {
    const LABEL: &str = "printed_keyword_basic_typecycling";
    const EXPECTED_KEYS: &[&str] = &["cycling_variants", "kind"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: PrintedKeywordBasicTypecyclingSpec = decode_strict(node, LABEL)?;
    if spec.kind != "printed_keyword_typecycling" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected kind \"printed_keyword_typecycling\", got \"{}\"",
            spec.kind
        )));
    }
    Ok(spec)
}

// 45. `ordered_combat_buff_spell_effect` (spell_effect)
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OrderedCombatBuffSpellEffectSpec {
    pub kind: String,
    pub power_delta: i32,
    pub toughness_delta: i32,
}

pub fn parse_ordered_combat_buff_spell_effect_spec(
    schema_version: u16,
    node: &Value,
) -> LoweringResult<OrderedCombatBuffSpellEffectSpec> {
    const LABEL: &str = "ordered_combat_buff_spell_effect";
    const EXPECTED_KEYS: &[&str] = &["kind", "power_delta", "toughness_delta"];
    require_v6(schema_version, LABEL)?;
    let map = expect_object(node, LABEL)?;
    require_exact_keys(map, EXPECTED_KEYS, LABEL)?;
    let spec: OrderedCombatBuffSpellEffectSpec = decode_strict(node, LABEL)?;
    if spec.kind != "ordered_combat_buff" {
        return Err(LoweringError::native(format!(
            "{LABEL} expected kind \"ordered_combat_buff\", got \"{}\"",
            spec.kind
        )));
    }
    Ok(spec)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn parses_specs_01_to_06() {
        let n1 = json!({
            "op": "counter_stack_target",
            "allow_land": false,
            "destination": "exile",
            "source_turn_up_counter": true
        });
        assert!(parse_face_down_turn_up_counter_exile_spec(6, &n1).is_ok());

        let n2 = json!({
            "op": "discard_random_cards",
            "count": 1,
            "player": "$context.defending_player"
        });
        assert!(parse_discard_random_defending_player_spec(6, &n2).is_ok());

        let n3 = json!({
            "handler_id": "ability.static.qualified-must-attack.v1",
            "version": 1,
            "scope": "controlled_creatures",
            "requirement": "must_attack_each_combat"
        });
        assert!(parse_qualified_modify_must_attack_static_spec(6, &n3).is_ok());

        let n4 = json!({
            "handler_id": "ability.static.crew-and-saddle-toughness-control.v1",
            "version": 1,
            "applies_to": "crew_and_saddle",
            "stat": "toughness"
        });
        assert!(parse_crew_saddle_toughness_control_static_spec(6, &n4).is_ok());

        let n5 = json!({
            "kind": "variable_x_ability_target",
            "max_targets": 1,
            "min_targets": 1,
            "uses_x": true
        });
        assert!(parse_variable_x_ability_target_envelope_spec(6, &n5).is_ok());

        let n6 = json!({
            "kind": "activated_combat_prevent",
            "ability_slot": "ab2",
            "prevent_amount": 0,
            "prevent_all": true
        });
        assert!(parse_activated_ability_combat_prevent_v6_spec(6, &n6).is_ok());
    }

    #[test]
    fn parses_specs_07_to_12() {
        let n7 = json!({
            "event": "optional_trigger_choice",
            "optional": true,
            "trigger_slot": "n2",
            "zone": "battlefield"
        });
        assert!(parse_optional_trigger_draw_discard_v6_spec(6, &n7).is_ok());

        let n8 = json!({
            "restriction_kind": "subtype_spell_or_ability",
            "ability_subtypes_any": ["hero"],
            "spell_subtypes_any": ["hero"]
        });
        assert!(parse_mana_restriction_hero_subtype_v1_spec(6, &n8).is_ok());

        let n9 = json!({
            "kind": "draw_and_extra_land_drop",
            "draw_count": 3,
            "extra_land_drops": 1
        });
        assert!(parse_spell_effect_extra_land_draw_v6_spec(6, &n9).is_ok());

        let n10 = json!({
            "event": "life.lost",
            "active_zone": "battlefield",
            "actor_scope": "opponent"
        });
        assert!(parse_life_lost_battlefield_trigger_event_spec(6, &n10).is_ok());

        let n11 = json!({
            "op": "phase_out_permanent",
            "subject_variant": "attached_or_target",
            "preserve_attachments": true
        });
        assert!(parse_phase_out_permanent_subject_variant_spec(6, &n11).is_ok());

        let n12 = json!({
            "kind": "printed_keyword_alias_set",
            "alias_group": "bead_equipment",
            "keyword_count": 3
        });
        assert!(parse_printed_keyword_multi_bead_set_spec(6, &n12).is_ok());
    }

    #[test]
    fn parses_specs_13_to_18() {
        let n13 = json!({
            "token_kind": "powerstone",
            "enters_tapped": true,
            "mana_restriction": "nonartifact_spell_blocked",
            "slot_variant": "trigger_n1_a"
        });
        assert!(parse_powerstone_token_trigger_slot_a_spec(6, &n13).is_ok());

        let n14 = json!({
            "rule_id": "rule.cast.prohibition.linked-exile-names.v1",
            "version": 1,
            "match_zone": "linked_exile"
        });
        assert!(parse_cast_prohibition_linked_exile_names_spec(6, &n14).is_ok());

        let n15 = json!({
            "kind": "entry_counter_bonus",
            "bonus_delta": 1,
            "applies_to_controller": true
        });
        assert!(parse_entry_counter_bonus_schema_v6_spec(6, &n15).is_ok());

        let n16 = json!({
            "kind": "dual_effect_target_envelope",
            "min_targets": 1,
            "max_targets": 1,
            "follow_up_action": "proliferate"
        });
        assert!(parse_proliferate_plus_target_envelope_spec(6, &n16).is_ok());

        let n17 = json!({
            "handler_id": "casting.morph.variable-x.v1",
            "version": 1,
            "face_down": true,
            "uses_x": true
        });
        assert!(parse_morph_variable_x_cast_option_spec(6, &n17).is_ok());

        let n18 = json!({
            "kind": "allowed_blocker_subject",
            "filter_subject": "enchanted_or_marked",
            "restrict_to_matching": true
        });
        assert!(parse_allowed_blocker_filter_subject_spec(6, &n18).is_ok());
    }

    #[test]
    fn parses_specs_19_to_24() {
        let n19 = json!({
            "handler_id": "continuous.as-unblocked-assignment.public-state",
            "version": 1,
            "requires_public_state": true
        });
        assert!(parse_unblocked_assignment_public_state_spec(6, &n19).is_ok());

        let n20 = json!({
            "kind": "printed_keyword_cycling_escape",
            "has_escape": true,
            "has_landcycling": true
        });
        assert!(parse_printed_keyword_cycling_escape_set_spec(6, &n20).is_ok());

        let n21 = json!({
            "op": "populate_multiple",
            "count": "$x",
            "schema_version": 6
        });
        assert!(parse_populate_count_schema_v6_spec(6, &n21).is_ok());

        let n22 = json!({
            "kind": "combat_state_combo",
            "must_be_attacking": true,
            "check_saddled_or_crewed": true
        });
        assert!(parse_combat_state_predicate_combo_spec(6, &n22).is_ok());

        let n23 = json!({
            "event": "etb_linked_exile_optional",
            "optional": true,
            "return_on_leave": true
        });
        assert!(parse_etb_exile_until_leaves_trigger_spec(6, &n23).is_ok());

        let n24 = json!({
            "handler_id": "participation.untap-step.conditional.v1",
            "mode": "subject_controller",
            "condition_metric": "counter_threshold"
        });
        assert!(parse_untap_step_conditional_participation_spec(6, &n24).is_ok());
    }

    #[test]
    fn parses_specs_25_to_30() {
        let n25 = json!({
            "template_id": "printed-keyword-list-v1",
            "trigger_scope": "combat",
            "require_keyword_list": true
        });
        assert!(parse_printed_combat_keyword_trigger_v1_spec(6, &n25).is_ok());

        let n26 = json!({
            "handler_id": "ability.static.enchanted-player-attack.v1",
            "version": 1,
            "must_attack_if_able": true
        });
        assert!(parse_enchanted_player_attack_static_spec(6, &n26).is_ok());

        let n27 = json!({
            "token_kind": "powerstone",
            "enters_tapped": true,
            "mana_restriction": "nonartifact_spell_blocked",
            "slot_variant": "trigger_n1_b"
        });
        assert!(parse_powerstone_token_trigger_slot_b_spec(6, &n27).is_ok());

        let n28 = json!({
            "op": "destroy_targets",
            "optional_destroy_roles_version": 1,
            "roles": ["artifact", "planeswalker"]
        });
        assert!(parse_optional_destroy_roles_destroy_targets_spec(6, &n28).is_ok());

        let n29 = json!({
            "event": "end_step_blink_optional",
            "optional": true,
            "return_zone": "battlefield"
        });
        assert!(parse_end_step_blink_trigger_envelope_spec(6, &n29).is_ok());

        let n30 = json!({
            "restriction_kind": "subtype_spell_or_ability",
            "ability_subtypes_any": ["villain"],
            "spell_subtypes_any": ["villain"]
        });
        assert!(parse_mana_restriction_villain_subtype_v1_spec(6, &n30).is_ok());
    }

    #[test]
    fn parses_specs_31_to_36() {
        let n31 = json!({
            "kind": "finite_shield_recipient",
            "recipient": "*",
            "amount": 1
        });
        assert!(parse_finite_prevention_shield_wildcard_spec(6, &n31).is_ok());

        let n32 = json!({
            "counter": "scream",
            "schema_version": 6,
            "is_named_counter": true
        });
        assert!(parse_counter_kind_scream_token_spec(6, &n32).is_ok());

        let n33 = json!({
            "op": "tap",
            "target": "$target.0",
            "require_battlefield_permanent": true
        });
        assert!(parse_tap_permanent_target_guard_spec(6, &n33).is_ok());

        let n34 = json!({
            "field": "double_faced_card",
            "expected": true,
            "schema_version": 6
        });
        assert!(parse_predicate_double_faced_card_flag_spec(6, &n34).is_ok());

        let n35 = json!({
            "kind": "activated_attach_instant",
            "ability_slot": "ab2",
            "instant_speed": true
        });
        assert!(parse_activated_attach_instant_speed_spec(6, &n35).is_ok());

        let n36 = json!({
            "counter": "hone",
            "schema_version": 6,
            "is_named_counter": true
        });
        assert!(parse_counter_kind_hone_token_spec(6, &n36).is_ok());
    }

    #[test]
    fn parses_specs_37_to_41() {
        let n37 = json!({
            "op": "create_token_and_equip",
            "token_count": 1,
            "attach_to_target": true
        });
        assert!(parse_create_and_equip_token_opcode_spec(6, &n37).is_ok());

        let n38 = json!({
            "op": "copy_stack_item",
            "source_variant": "context_stack_ref",
            "may_choose_new_targets": true
        });
        assert!(parse_copy_stack_item_context_source_spec(6, &n38).is_ok());

        let n39 = json!({
            "watcher": "watched_combat_damage_draw",
            "duration": "until_end_of_turn",
            "draw_per_damage": true
        });
        assert!(parse_delayed_watcher_combat_damage_draw_spec(6, &n39).is_ok());

        let n40 = json!({
            "event": "spell.cast",
            "self_only": true,
            "batch_modifier_allowed": false
        });
        assert!(parse_self_spell_cast_modifier_guard_spec(6, &n40).is_ok());

        let n41 = json!({
            "metric": "controller_permanent_left_this_turn",
            "scope": "controller",
            "schema_version": 6
        });
        assert!(parse_turn_history_permanent_left_metric_spec(6, &n41).is_ok());
    }

    #[test]
    fn parses_specs_42_to_45() {
        let n42 = json!({
            "op": "offer_optional_payment",
            "affected_player_sacrifice_alternative": true,
            "payment_kind": "sacrifice_alternative"
        });
        assert!(parse_affected_player_sacrifice_alternative_spec(6, &n42).is_ok());

        let n43 = json!({
            "op": "choose_cards_apnap",
            "equipped_damage_discard_player_version": 1,
            "zone": "hand"
        });
        assert!(parse_equipped_damage_discard_player_v1_spec(6, &n43).is_ok());

        let n44 = json!({
            "kind": "printed_keyword_typecycling",
            "cycling_variants": ["forestcycling", "mountaincycling"]
        });
        assert!(parse_printed_keyword_basic_typecycling_spec(6, &n44).is_ok());

        let n45 = json!({
            "kind": "ordered_combat_buff",
            "power_delta": 1,
            "toughness_delta": 1
        });
        assert!(parse_ordered_combat_buff_spell_effect_spec(6, &n45).is_ok());
    }

    #[test]
    fn rejects_pre_v6_schema_versions() {
        let n1 = json!({
            "op": "counter_stack_target",
            "allow_land": false,
            "destination": "exile",
            "source_turn_up_counter": true
        });
        assert!(parse_face_down_turn_up_counter_exile_spec(5, &n1).is_err());
        let n21 = json!({
            "op": "populate_multiple",
            "count": "$x",
            "schema_version": 6
        });
        assert!(parse_populate_count_schema_v6_spec(5, &n21).is_err());
        let n45 = json!({
            "kind": "ordered_combat_buff",
            "power_delta": 1,
            "toughness_delta": 1
        });
        assert!(parse_ordered_combat_buff_spell_effect_spec(0, &n45).is_err());
    }

    #[test]
    fn rejects_unknown_keys_and_wrong_discriminators() {
        let extra = json!({
            "op": "counter_stack_target",
            "allow_land": false,
            "destination": "exile",
            "source_turn_up_counter": true,
            "unexpected": true
        });
        assert!(parse_face_down_turn_up_counter_exile_spec(6, &extra).is_err());

        let bad_disc = json!({
            "op": "wrong_discriminator",
            "allow_land": false,
            "destination": "exile",
            "source_turn_up_counter": true
        });
        assert!(parse_face_down_turn_up_counter_exile_spec(6, &bad_disc).is_err());

        let missing = json!({
            "op": "choose_cards_apnap"
        });
        assert!(parse_equipped_damage_discard_player_v1_spec(6, &missing).is_err());
    }
}
