//! Closed Lane A lowering for `delayed_trigger` effect instructions.
//!
//! Covers the three Wave 4 CR 603.7 delayed-trigger envelopes:
//! 1. Next-turn upkeep draw (`next_turn_after_sequence: "$turn_sequence"` → `DelayedScheduleTiming::NextAnyUpkeep`).
//! 2. Next end-step fixed token creation (`phase: "ending", step: "end_step"` → `DelayedScheduleTiming::NextEndStep`).
//! 3. Next end-step permanent destruction (`next_end_step_destruction_version: 1`, `source: null`
//!    on the inner `destroy_all` → `DelayedScheduleTiming::NextEndStep`, e.g. Bearer of the Heavens).
//!
//! Strictly rejects `fixed_combats_after_main` (Wave 5),
//! singleton watchers and any unrecognized keys or shapes.
//! Validates the closed `next_cast_copy` envelope (`schema_version` 1 and 2) via
//! [`NextCastCopySpec`], while remaining fail-closed pending the `rules-runtime`
//! same-turn cast-watcher, `CopyStackItem` retarget choice, and commander-cast-count contracts.

pub(crate) mod scheduled_actions;

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{
    DelayedScheduleTiming, ExtraCombatPhaseMode, ExtraCombatPlan, ExtraCombatRider,
    ExtraCombatUntapScope, NextCastSpellScope, Operation, RecipientRef, StackCopySource,
    StackCopyTargetMode,
};
use _np_rules_native::game::artifacts::instruction_path::InstructionBranch;
use _np_rules_native::game::artifacts::object_predicate::ControllerRelation;
use _np_rules_native::game::artifacts::recipient::{DestructionBatch, RegenerationPolicy};
use _np_rules_native::game::artifacts::{
    AbilityDefinition, AbilityId, AbilityKind, TokenDefinition, TriggerEvent,
};
use _np_rules_native::game::state::Zone;

use super::context::{
    LoweringContext, LoweringResult, MAX_CHILD_DEPTH, err, exact_bool, exact_str,
    has_exact_keys, require_version_one,
};
use super::instructions::lower_instruction_with_derivatives;
use super::predicates::lower_object_predicate;

const STANDARD_KEYS: &[&str] = &[
    "condition",
    "controller",
    "event",
    "label",
    "once",
    "op",
    "stack",
];

const DESTRUCTION_KEYS: &[&str] = &[
    "condition",
    "controller",
    "event",
    "label",
    "next_end_step_destruction_version",
    "once",
    "op",
    "source_binding",
    "stack",
];

const PACT_KEYS: &[&str] = &[
    "condition",
    "controller",
    "event",
    "label",
    "once",
    "op",
    "source",
    "stack",
];

const UPKEEP_CONDITION_KEYS: &[&str] = &["next_turn_after_sequence", "phase", "step"];
const PACT_CONDITION_KEYS: &[&str] = &["phase", "player", "step"];
const END_STEP_CONDITION_KEYS: &[&str] = &["phase", "step"];
const DRAW_EFFECT_KEYS: &[&str] = &["count", "op", "player", "private"];
const DESTROY_SET_KEYS: &[&str] = &[
    "controller_relation",
    "exclude_source",
    "query",
    "target_controller",
];

const SINGLETON_WATCHER_KEYS: &[&str] = &[
    "received_damage_watch",
    "turn_creature_cast_draw",
    "exile_count_reveal_v1",
    "same_turn_life_gain_opponent_loss",
    "watched_combat_damage_draw",
    "combat_damage_controller_reflection_version",
    "grouped_controlled_combat_monarch",
    "watched_attack_on_monarch",
    "next_end_step_land_untap_version",
    "same_turn_noncreature_keyword",
    "same_turn_spell_cast_counter",
    "next_creature_cast_haste",
    "next_creature_cast_entry_counter",
    "eot_subtype_combat_damage_version",
    "opposing_creature_death_monarch",
    "declared_combat_counter",
    "controlled_opponent_combat_token",
    "linked_power_toughness_exile",
];

const DESTRUCTION_SOURCE_BINDING: &str = "$context.targeting_source_characteristics";

const NEXT_CAST_COPY_KEYS: &[&str] = &["controller", "next_cast_copy", "op"];
const NEXT_CAST_COPY_SPEC_KEYS: &[&str] = &[
    "copies",
    "maximum_mana_value",
    "schema_version",
    "scope",
];
const NEXT_CAST_COMMANDER_CAST_COUNT: &str = "controller_commander_cast_count";

/// Spell-type scope for a CR 603.7 delayed `next_cast_copy` watcher.
/// Mirrors `quorune.event_spell_copy_model.NextCastCopySpec.scope`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) enum NextCastCopyScope {
    InstantOrSorcery,
    Lesson,
    Any,
}

/// Copy count policy for a CR 603.7 delayed `next_cast_copy` watcher.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) enum NextCastCopyCount {
    Fixed(u8),
    CommanderCastCount,
}

/// Closed typed representation of a `delayed_trigger` `next_cast_copy` payload.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) struct NextCastCopySpec {
    pub scope: NextCastCopyScope,
    pub maximum_mana_value: Option<u32>,
    pub copies: NextCastCopyCount,
    pub schema_version: u8,
}

/// Lowered CR 603.7 delayed trigger scheduling instruction together with the
/// companion body instruction that must execute when the delayed boundary fires.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(super) struct LoweredDelayedTrigger {
    pub schedule: Operation,
    pub companion_ability_id: AbilityId,
    pub companion_instructions: Vec<Operation>,
}

/// `OPCODE_TABLE` entrypoint for `"delayed_trigger"`.
///
/// Matches the exact `Handler` signature used in `lowering::instructions`.
pub(super) fn lower_delayed_trigger(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("fixed_combats_after_main") {
        return lower_fixed_combats_after_main(ctx, map, targets);
    }
    Ok(lower_delayed_trigger_with_companion(ctx, map, targets, derivatives)?.schedule)
}

fn lower_fixed_combats_after_main(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "delayed_trigger fixed_combats_after_main requires schema version 6+",
        ));
    }
    if !map_has_exact_keys(map, &["op", "fixed_combats_after_main"]) {
        return Err(err(
            "delayed_trigger fixed_combats_after_main accepts only op and fixed_combats_after_main",
        ));
    }
    if !targets.is_empty() {
        return Err(err(
            "delayed_trigger fixed_combats_after_main requires empty targets",
        ));
    }
    if exact_str(&map["op"], "delayed_trigger.op")? != "delayed_trigger" {
        return Err(err("delayed_trigger op mismatch"));
    }
    let code = map["fixed_combats_after_main"]
        .as_u64()
        .ok_or_else(|| err("fixed_combats_after_main must be an integer"))?;
    let plan = match code {
        1 => ExtraCombatPlan {
            untap: ExtraCombatUntapScope::None,
            phase_mode: ExtraCombatPhaseMode::TwoCombatsAfterMainUntapTurnAttackersEachCombat,
            rider: ExtraCombatRider::None,
        },
        2 => ExtraCombatPlan {
            untap: ExtraCombatUntapScope::TurnAttackers,
            phase_mode: ExtraCombatPhaseMode::CombatAndMainAfterMain,
            rider: ExtraCombatRider::None,
        },
        3 => ExtraCombatPlan {
            untap: ExtraCombatUntapScope::ControlledTurnAttackers,
            phase_mode: ExtraCombatPhaseMode::CombatAndMainAfterOwnMain,
            rider: ExtraCombatRider::None,
        },
        4 => {
            let Some(ability) = ctx.current_ability else { return Err(err("extra combat lacks its entry trigger")); };
            if ability.event != "permanent.enter.self" || ability.active_zone != "battlefield"
                || !ability.has_coverage("intervening_condition")
                || ability.event_condition != Some(serde_json::json!({"all":[
                    {"field":"controller","op":"eq","value":"$source.controller"},
                    {"field":"own_main_phase_for_combat","op":"eq","value":true}
                ]}))
            {
                return Err(err("next-attack untap requires the controller's own main phase entry"));
            }
            return Ok(Operation::Sequence { body: vec![
                Operation::ScheduleExtraCombat { plan: ExtraCombatPlan {
                    untap: ExtraCombatUntapScope::None,
                    phase_mode: ExtraCombatPhaseMode::CombatAndMainAfterOwnMain,
                    rider: ExtraCombatRider::None,
                }},
                Operation::ScheduleDelayedTrigger {
                    timing: DelayedScheduleTiming::SameTurnNextAttack,
                    ability_id: companion_ability_id(ctx)?, bind_source: false, object_binding: None,
                },
            ]});
        }
        5 => ExtraCombatPlan {
            untap: ExtraCombatUntapScope::ControlledCreatures,
            phase_mode: ExtraCombatPhaseMode::OneCombatAfterOwnMain,
            rider: ExtraCombatRider::None,
        },
        7 => ExtraCombatPlan {
            untap: ExtraCombatUntapScope::None,
            phase_mode:
                ExtraCombatPhaseMode::CombatAndMainAfterFirstPostcombatMainUntapTurnAttackers,
            rider: ExtraCombatRider::None,
        },
        other => {
            return Err(err(format!(
                "delayed_trigger `fixed_combats_after_main` code {other} is not supported"
            )));
        }
    };
    Ok(Operation::ScheduleExtraCombat { plan })
}

/// Lower a Lane A `delayed_trigger` node into both its `ScheduleDelayedTrigger`
/// operation and its companion delayed-boundary body instruction.
pub(super) fn lower_delayed_trigger_with_companion(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<LoweredDelayedTrigger> {
    if ctx.schema_version < 6 {
        return Err(err("delayed_trigger requires schema version 6+"));
    }

    if map.contains_key("next_cast_copy") {
        let spec = parse_next_cast_copy(map).map_err(|parse_err| {
            err(format!(
                "delayed_trigger `next_cast_copy` spell-cast copy watcher is deferred (invalid envelope: {})",
                parse_err.message
            ))
        })?;
        return lower_next_cast_copy(ctx, spec);
    }

    if map.contains_key("same_turn_spell_cast_counter") || map.contains_key("same_turn_noncreature_keyword") {
        return lower_saga_cast_rider(ctx, map, targets);
    }
    if map.get("turn_creature_cast_draw").and_then(Value::as_u64) == Some(2) {
        return lower_same_turn_creature_enchantment_draw(ctx, map, targets);
    }
    if map.get("turn_creature_cast_draw").and_then(Value::as_u64) == Some(1) {
        return lower_same_turn_creature_cast_draw(ctx, map, targets);
    }
    reject_deferred_watcher_keys(map)?;

    if map.contains_key("next_end_step_destruction_version") {
        return lower_next_end_step_destruction(ctx, map);
    }

    if map_has_exact_keys(map, PACT_KEYS) && is_pact_pay_or_lose_envelope(map) {
        return lower_upkeep_payment(ctx, map);
    }

    if !map_has_exact_keys(map, STANDARD_KEYS) {
        return Err(err(
            "delayed_trigger has unsupported or missing envelope keys",
        ));
    }

    validate_common_envelope(map)?;

    let condition = map["condition"]
        .as_object()
        .ok_or_else(|| err("delayed_trigger `condition` must be a JSON object"))?;
    let dynamic_effect = extract_single_dynamic_effect(map)?;

    if has_exact_keys(
        &map["condition"],
        UPKEEP_CONDITION_KEYS,
        "delayed_trigger.condition",
    )
    .is_ok()
    {
        if exact_str(
            &condition["next_turn_after_sequence"],
            "condition.next_turn_after_sequence",
        )? != "$turn_sequence"
            || exact_str(&condition["phase"], "condition.phase")? != "beginning"
            || exact_str(&condition["step"], "condition.step")? != "upkeep"
        {
            return Err(err(
                "delayed_trigger upkeep condition must match next_turn_after_sequence `$turn_sequence` beginning/upkeep",
            ));
        }

        let companion_instruction = lower_slowtrip_draw(dynamic_effect)?;
        let companion_ability_id = companion_ability_id(ctx)?;
        return Ok(LoweredDelayedTrigger {
            schedule: Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::NextAnyUpkeep,
                ability_id: companion_ability_id.clone(),
                bind_source: false,
                object_binding: None,
            },
            companion_ability_id,
            companion_instructions: vec![companion_instruction],
        });
    }

    if has_exact_keys(
        &map["condition"],
        END_STEP_CONDITION_KEYS,
        "delayed_trigger.condition",
    )
    .is_ok()
    {
        if exact_str(&condition["phase"], "condition.phase")? != "ending"
            || exact_str(&condition["step"], "condition.step")? != "end_step"
        {
            return Err(err(
                "delayed_trigger end-step condition must match ending/end_step",
            ));
        }

        let companion_ability_id = companion_ability_id(ctx)?;
        let companion_instruction =
            lower_end_step_create_token(ctx, &companion_ability_id, dynamic_effect, derivatives)?;
        return Ok(LoweredDelayedTrigger {
            schedule: Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::NextEndStep,
                ability_id: companion_ability_id.clone(),
                bind_source: false,
                object_binding: None,
            },
            companion_ability_id,
            companion_instructions: vec![companion_instruction],
        });
    }

    Err(err(
        "delayed_trigger condition must be next_turn_after_sequence upkeep or ending/end_step",
    ))
}

fn lower_saga_cast_rider(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<LoweredDelayedTrigger> {
    use _np_rules_native::game::artifacts::cast_watch::SagaCastRider;
    let fail = || err("recurring cast rider requires its exact untargeted Saga chapter");
    let (key, rider) = if map.contains_key("same_turn_spell_cast_counter") {
        ("same_turn_spell_cast_counter", SagaCastRider::Counter)
    } else {
        ("same_turn_noncreature_keyword", SagaCastRider::DoubleStrike)
    };
    let ability = ctx.current_ability.ok_or_else(fail)?;
    let chapter = ability.event.strip_prefix("saga.chapter.").and_then(|chapter| chapter.parse::<u8>().ok())
        .ok_or_else(fail)?;
    if ctx.schema_version < 6 || !rider.valid_chapter(chapter) || ctx.current_mode.is_some()
        || ctx.has_instruction_children() || ctx.current_instruction_index != Some(0)
        || !targets.is_empty() || ability.target_schema.is_some() || ability.active_zone != "battlefield"
        || !matches!(ability.effects.as_slice(), [effect] if effect.as_object() == Some(map))
        || !map_has_exact_keys(map, &["op", "controller", key])
        || map["op"] != "delayed_trigger" || map["controller"] != "$controller"
        || map[key].as_u64() != Some(1)
        || ![rider.capability(), "counter.producer.saga_lore", "trigger.event.normalized_spell_cast",
            "trigger.placement.apnap", "target.revalidate_resolution"]
            .into_iter().all(|capability| ctx.has_capability(capability))
    {
        return Err(fail());
    }
    let companion_ability_id = companion_ability_id(ctx)?;
    Ok(LoweredDelayedTrigger {
        schedule: Operation::ScheduleDelayedTrigger {
            timing: DelayedScheduleTiming::SagaCastRider { rider }, ability_id: companion_ability_id.clone(),
            bind_source: false, object_binding: None,
        },
        companion_ability_id,
        companion_instructions: vec![rider.effect()],
    })
}

fn lower_same_turn_creature_enchantment_draw(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<LoweredDelayedTrigger> {
    if map != serde_json::json!({
        "op":"delayed_trigger", "controller":"$controller",
        "entry_types":["creature","enchantment"], "turn_creature_cast_draw":2,
    }).as_object().unwrap()
        || !targets.is_empty() || !crate::lowering::context::is_spell_source(ctx)
        || ctx.has_instruction_children() || ctx.current_mode.is_some() || ctx.current_instruction_index != Some(0)
        || !ctx.current_ability.is_some_and(|ability|
            ability.target_schema.is_none() && matches!(ability.effects.as_slice(), [node] if node.as_object() == Some(map)))
        || !["trigger.delayed.same_turn_creature_enchantment_draw", "trigger.event.normalized_zone_change",
            "trigger.placement.apnap", "zone.draw.library_to_hand"].into_iter().all(|cap| ctx.has_capability(cap))
    {
        return Err(err("creature or enchantment entry watcher requires the complete untargeted spell"));
    }
    let companion_ability_id = companion_ability_id(ctx)?;
    Ok(LoweredDelayedTrigger {
        schedule: Operation::ScheduleDelayedTrigger {
            timing: DelayedScheduleTiming::SameTurnCreatureOrEnchantmentEntries,
            ability_id: companion_ability_id.clone(), bind_source: false, object_binding: None,
        },
        companion_ability_id,
        companion_instructions: vec![Operation::Draw { amount: 1 }],
    })
}

fn lower_same_turn_creature_cast_draw(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<LoweredDelayedTrigger> {
    if !map_has_exact_keys(map, &["op", "controller", "turn_creature_cast_draw"])
        || map["op"].as_str() != Some("delayed_trigger")
        || map["controller"].as_str() != Some("$controller")
        || !targets.is_empty()
        || !crate::lowering::context::is_spell_source(ctx)
        || ctx.has_instruction_children() || ctx.current_mode.is_some()
        || ctx.current_instruction_index != Some(0)
        || !ctx.current_ability.is_some_and(|ability|
            ability.effects.len() == 1 && ability.effects[0].as_object() == Some(map))
        || !["trigger.event.normalized_spell_cast", "trigger.placement.apnap", "zone.draw.library_to_hand"]
            .into_iter().all(|cap| ctx.has_capability(cap))
    {
        return Err(err("turn_creature_cast_draw requires its closed untargeted spell"));
    }
    let companion_ability_id = companion_ability_id(ctx)?;
    Ok(LoweredDelayedTrigger {
        schedule: Operation::ScheduleDelayedTrigger {
            timing: DelayedScheduleTiming::SameTurnCreatureCasts,
            ability_id: companion_ability_id.clone(),
            bind_source: false,
            object_binding: None,
        },
        companion_ability_id,
        companion_instructions: vec![Operation::Draw { amount: 1 }],
    })
}

fn lower_next_end_step_destruction(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<LoweredDelayedTrigger> {
    if !map_has_exact_keys(map, DESTRUCTION_KEYS) {
        return Err(err(
            "next_end_step_destruction_version delayed_trigger has unsupported or missing envelope keys",
        ));
    }

    require_version_one(
        &map["next_end_step_destruction_version"],
        "next_end_step_destruction_version",
    )?;
    if exact_str(&map["source_binding"], "source_binding")? != DESTRUCTION_SOURCE_BINDING {
        return Err(err(
            "next_end_step_destruction_version requires source_binding `$context.targeting_source_characteristics`",
        ));
    }
    validate_common_envelope(map)?;

    let condition = has_exact_keys(
        &map["condition"],
        END_STEP_CONDITION_KEYS,
        "next_end_step_destruction_version condition",
    )?;
    if exact_str(&condition["phase"], "condition.phase")? != "ending"
        || exact_str(&condition["step"], "condition.step")? != "end_step"
    {
        return Err(err(
            "next_end_step_destruction_version condition must match ending/end_step",
        ));
    }

    let dynamic_effect = extract_single_dynamic_effect(map)?;
    let companion_instruction = lower_null_source_destroy_all(ctx, dynamic_effect)?;
    let companion_ability_id = companion_ability_id(ctx)?;
    Ok(LoweredDelayedTrigger {
        schedule: Operation::ScheduleDelayedTrigger {
            timing: DelayedScheduleTiming::NextEndStep,
            ability_id: companion_ability_id.clone(),
            bind_source: false,
            object_binding: None,
        },
        companion_ability_id,
        companion_instructions: vec![companion_instruction],
    })
}

fn lower_next_cast_copy(
    ctx: &LoweringContext<'_>,
    spec: NextCastCopySpec,
) -> LoweringResult<LoweredDelayedTrigger> {
    let copies = match spec.copies {
        NextCastCopyCount::Fixed(count) => count,
        NextCastCopyCount::CommanderCastCount => {
            return Err(err(format!(
                "delayed_trigger `next_cast_copy` spell-cast copy watcher is deferred (v{} {:?}, max_mv={:?}, copies={:?}): missing commander-cast-count dynamic copy expression",
                spec.schema_version, spec.scope, spec.maximum_mana_value, spec.copies
            )));
        }
    };
    let scope = match spec.scope {
        NextCastCopyScope::InstantOrSorcery => NextCastSpellScope::InstantOrSorcery,
        NextCastCopyScope::Lesson => NextCastSpellScope::Lesson,
        NextCastCopyScope::Any => NextCastSpellScope::Any,
    };
    let companion_ability_id = companion_ability_id(ctx)?;
    let copy_op = Operation::CopyStackItem {
        source: StackCopySource::EventSpellCopySource,
        target_mode: StackCopyTargetMode::Retarget,
    };
    Ok(LoweredDelayedTrigger {
        schedule: Operation::ScheduleDelayedTrigger {
            timing: DelayedScheduleTiming::SameTurnNextSpellCast {
                scope,
                maximum_mana_value: spec.maximum_mana_value,
            },
            ability_id: companion_ability_id.clone(),
            bind_source: false,
            object_binding: None,
        },
        companion_ability_id,
        companion_instructions: vec![copy_op; usize::from(copies)],
    })
}

fn parse_next_cast_copy(map: &Map<String, Value>) -> LoweringResult<NextCastCopySpec> {
    if !map_has_exact_keys(map, NEXT_CAST_COPY_KEYS) {
        return Err(err(
            "next_cast_copy delayed_trigger must have exact keys `op`, `controller`, `next_cast_copy`",
        ));
    }
    if exact_str(&map["op"], "op")? != "delayed_trigger" {
        return Err(err("next_cast_copy `op` must be `delayed_trigger`"));
    }
    if exact_str(&map["controller"], "controller")? != "$controller" {
        return Err(err("next_cast_copy `controller` must be `$controller`"));
    }
    let spec_map = has_exact_keys(
        &map["next_cast_copy"],
        NEXT_CAST_COPY_SPEC_KEYS,
        "delayed_trigger.next_cast_copy",
    )?;
    let schema_version = match spec_map["schema_version"].as_u64() {
        Some(1) => 1u8,
        Some(2) => 2u8,
        _ => {
            return Err(err(
                "next_cast_copy `schema_version` must be integer 1 or 2",
            ));
        }
    };
    let scope = match exact_str(&spec_map["scope"], "next_cast_copy.scope")? {
        "instant_or_sorcery" => NextCastCopyScope::InstantOrSorcery,
        "lesson" => NextCastCopyScope::Lesson,
        "any" => NextCastCopyScope::Any,
        other => {
            return Err(err(format!(
                "next_cast_copy `scope` must be `instant_or_sorcery`, `lesson`, or `any`, got `{other}`"
            )));
        }
    };
    let maximum_mana_value = match &spec_map["maximum_mana_value"] {
        Value::Null => None,
        value => {
            let raw = value.as_u64().ok_or_else(|| {
                err("next_cast_copy `maximum_mana_value` must be null or a non-negative integer")
            })?;
            let parsed = u32::try_from(raw)
                .map_err(|_| err("next_cast_copy `maximum_mana_value` exceeds u32 range"))?;
            Some(parsed)
        }
    };
    let copies = if schema_version == 2 {
        if exact_str(&spec_map["copies"], "next_cast_copy.copies")?
            != NEXT_CAST_COMMANDER_CAST_COUNT
        {
            return Err(err(
                "next_cast_copy schema_version 2 requires `copies: \"controller_commander_cast_count\"`",
            ));
        }
        if scope != NextCastCopyScope::InstantOrSorcery || maximum_mana_value.is_some() {
            return Err(err(
                "next_cast_copy schema_version 2 requires `scope: \"instant_or_sorcery\"` and `maximum_mana_value: null`",
            ));
        }
        NextCastCopyCount::CommanderCastCount
    } else {
        match spec_map["copies"].as_u64() {
            Some(1) => NextCastCopyCount::Fixed(1),
            Some(2) => NextCastCopyCount::Fixed(2),
            _ => {
                return Err(err(
                    "next_cast_copy schema_version 1 requires integer `copies` of 1 or 2",
                ));
            }
        }
    };
    Ok(NextCastCopySpec {
        scope,
        maximum_mana_value,
        copies,
        schema_version,
    })
}

fn reject_deferred_watcher_keys(map: &Map<String, Value>) -> LoweringResult<()> {
    if map.contains_key("fixed_combats_after_main") {
        return Err(err(
            "delayed_trigger `fixed_combats_after_main` extra-combat phase insertion is deferred",
        ));
    }
    for key in SINGLETON_WATCHER_KEYS {
        if map.contains_key(*key) {
            return Err(err(format!(
                "delayed_trigger singleton watcher `{key}` is deferred"
            )));
        }
    }
    Ok(())
}

fn lower_upkeep_payment(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<LoweredDelayedTrigger> {
    use _np_rules_native::game::artifacts::ManaCost;
    use super::context::{exact_u16, is_spell_source};

    validate_common_envelope(map)?;
    if !is_spell_source(ctx)
        || !ctx.has_capability("trigger.delayed.fixed_upkeep_payment")
        || !ctx.has_capability("trigger.placement.apnap")
    {
        return Err(err("pay_or_lose requires a fixed upkeep payment on a resolving spell"));
    }
    let stack = has_exact_keys(&map["stack"], &["context", "label"], "pay_or_lose.stack")?;
    if stack["label"] != map["label"] {
        return Err(err("pay_or_lose delayed labels disagree"));
    }
    has_exact_keys(&stack["context"], &["dynamic_effects"], "pay_or_lose.context")?;
    let effect = has_exact_keys(
        extract_single_dynamic_effect(map)?, &["op", "cost"], "pay_or_lose.effect",
    )?;
    let cost = effect["cost"].as_object()
        .ok_or_else(|| err("pay_or_lose requires a fixed mana cost"))?;
    if cost.len() != 2 || !cost.contains_key("GENERIC") {
        return Err(err("pay_or_lose requires generic mana and one color"));
    }
    let generic = exact_u16(&cost["GENERIC"], "pay_or_lose.generic")?;
    let mut colored = [0u16; 6];
    for (symbol, value) in cost {
        if symbol == "GENERIC" {
            continue;
        }
        let color = super::context::mana_color_from_symbol(symbol)
            .filter(|_| matches!(symbol.as_str(), "B" | "U" | "R" | "G"))
            .ok_or_else(|| err("pay_or_lose requires a recognized color"))?;
        let amount = exact_u16(value, "pay_or_lose.colored")?;
        if generic == 0 || amount == 0 {
            return Err(err("pay_or_lose costs must be positive"));
        }
        colored[color.index()] = amount;
    }
    let companion_ability_id = companion_ability_id(ctx)?;
    Ok(LoweredDelayedTrigger {
        schedule: Operation::ScheduleDelayedTrigger {
            timing: DelayedScheduleTiming::NextOwnUpkeep,
            ability_id: companion_ability_id.clone(),
            bind_source: false,
            object_binding: None,
        },
        companion_ability_id,
        companion_instructions: vec![Operation::OfferOptionalManaPayment {
            payer: RecipientRef::Controller,
            price: ManaCost { generic, colored },
            then_body: Vec::new(),
            else_body: vec![Operation::LoseOnUnpaidUpkeep],
        }],
    })
}

fn is_pact_pay_or_lose_envelope(map: &Map<String, Value>) -> bool {
    let Some(condition) = map.get("condition").and_then(Value::as_object) else {
        return false;
    };
    if !map_has_exact_keys(condition, PACT_CONDITION_KEYS)
        || condition.get("player").and_then(Value::as_str) != Some("controller")
        || condition.get("phase").and_then(Value::as_str) != Some("beginning")
        || condition.get("step").and_then(Value::as_str) != Some("upkeep")
    {
        return false;
    }
    if map.get("source").and_then(Value::as_str) != Some("$source") {
        return false;
    }
    let Some(effects) = map
        .get("stack")
        .and_then(Value::as_object)
        .and_then(|stack| stack.get("context"))
        .and_then(Value::as_object)
        .and_then(|context| context.get("dynamic_effects"))
        .and_then(Value::as_array)
    else {
        return false;
    };
    effects.len() == 1
        && effects[0]
            .as_object()
            .and_then(|effect| effect.get("op"))
            .and_then(Value::as_str)
            == Some("pay_or_lose")
}

fn validate_common_envelope(map: &Map<String, Value>) -> LoweringResult<()> {
    if exact_str(&map["op"], "op")? != "delayed_trigger" {
        return Err(err("delayed_trigger `op` must be `delayed_trigger`"));
    }
    if exact_str(&map["event"], "event")? != "step.begin" {
        return Err(err("delayed_trigger `event` must be `step.begin`"));
    }
    if exact_str(&map["controller"], "controller")? != "$controller" {
        return Err(err("delayed_trigger `controller` must be `$controller`"));
    }
    if !exact_bool(&map["once"], "once")? {
        return Err(err("delayed_trigger `once` must be `true`"));
    }
    let _label = exact_str(&map["label"], "label")?;
    Ok(())
}

fn extract_single_dynamic_effect<'a>(map: &'a Map<String, Value>) -> LoweringResult<&'a Value> {
    let stack = map["stack"]
        .as_object()
        .ok_or_else(|| err("delayed_trigger `stack` must be a JSON object"))?;
    let context = stack
        .get("context")
        .and_then(Value::as_object)
        .ok_or_else(|| err("delayed_trigger `stack.context` must be a JSON object"))?;
    let effects = context
        .get("dynamic_effects")
        .and_then(Value::as_array)
        .ok_or_else(|| {
            err("delayed_trigger `stack.context.dynamic_effects` must be a JSON array")
        })?;
    if effects.len() != 1 {
        return Err(err(
            "delayed_trigger Lane A requires exactly one dynamic_effects entry",
        ));
    }
    Ok(&effects[0])
}

fn lower_slowtrip_draw(effect: &Value) -> LoweringResult<Operation> {
    let map = has_exact_keys(
        effect,
        DRAW_EFFECT_KEYS,
        "delayed_trigger upkeep dynamic effect",
    )?;
    if exact_str(&map["op"], "dynamic_effects[0].op")? != "draw"
        || exact_str(&map["player"], "dynamic_effects[0].player")? != "$controller"
        || map["count"].as_u64() != Some(1)
        || !exact_bool(&map["private"], "dynamic_effects[0].private")?
    {
        return Err(err(
            "delayed_trigger upkeep dynamic effect must draw 1 private card for `$controller`",
        ));
    }
    Ok(Operation::Draw { amount: 1 })
}

fn lower_end_step_create_token(
    ctx: &LoweringContext<'_>,
    companion_ability_id: &AbilityId,
    effect: &Value,
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let map = effect
        .as_object()
        .ok_or_else(|| err("delayed_trigger end-step dynamic effect must be a JSON object"))?;
    if map.get("op").and_then(Value::as_str) != Some("create_token") {
        return Err(err(
            "delayed_trigger end-step dynamic effect must have op `create_token`",
        ));
    }
    let parent_ability = ctx
        .current_ability
        .ok_or_else(|| err("delayed_trigger requires an active ability context"))?;
    let mut companion_ability = parent_ability.clone();
    companion_ability.key = companion_ability_id.clone();
    companion_ability.ability_id = companion_ability_id.clone();
    let companion_ctx = LoweringContext {
        current_ability: Some(&companion_ability),
        current_instruction_index: Some(0),
        instruction_children: [None; MAX_CHILD_DEPTH],
        instruction_child_depth: 0,
        current_mode: None,
        ..*ctx
    };
    let op = lower_instruction_with_derivatives(&companion_ctx, effect, &[], derivatives)?;
    if !matches!(op, Operation::CreateToken { .. }) {
        return Err(err(
            "delayed_trigger end-step token effect must lower to Operation::CreateToken",
        ));
    }
    Ok(op)
}

/// Bearer of the Heavens's inner `destroy_all` has `"source": null`, whereas
/// `instructions::lower_destroy_all` requires `"source": "$source"`.
fn lower_null_source_destroy_all(
    ctx: &LoweringContext<'_>,
    effect: &Value,
) -> LoweringResult<Operation> {
    let map = effect
        .as_object()
        .ok_or_else(|| err("delayed_trigger destruction dynamic effect must be a JSON object"))?;
    if map.get("op").and_then(Value::as_str) != Some("destroy_all") {
        return Err(err(
            "next_end_step_destruction_version dynamic effect must have op `destroy_all`",
        ));
    }
    if map.get("source") != Some(&Value::Null) {
        return Err(err(
            "next_end_step_destruction_version destroy_all requires `source: null`",
        ));
    }
    let regeneration = match map.get("regeneration_prohibited") {
        None => RegenerationPolicy::Allowed,
        Some(value) => {
            if exact_bool(value, "destroy_all.regeneration_prohibited")? {
                RegenerationPolicy::Prohibited
            } else {
                RegenerationPolicy::Allowed
            }
        }
    };
    let expected_len = if map.contains_key("regeneration_prohibited") {
        4
    } else {
        3
    };
    if map.len() != expected_len || !map.contains_key("set") {
        return Err(err(
            "next_end_step_destruction_version destroy_all has unexpected or missing fields",
        ));
    }
    let selector = has_exact_keys(
        &map["set"],
        DESTROY_SET_KEYS,
        "next_end_step_destruction_version destroy_all `set`",
    )?;
    if exact_bool(&selector["exclude_source"], "set.exclude_source")? {
        return Err(err(
            "next_end_step_destruction_version destroy_all requires `exclude_source: false`",
        ));
    }
    if exact_str(&selector["controller_relation"], "set.controller_relation")? != "any" {
        return Err(err(
            "next_end_step_destruction_version destroy_all requires `controller_relation: any`",
        ));
    }
    if selector["target_controller"] != Value::Null {
        return Err(err(
            "next_end_step_destruction_version destroy_all requires `target_controller: null`",
        ));
    }
    let predicate = lower_object_predicate(
        &selector["query"],
        &[Zone::Battlefield],
        ControllerRelation::Any,
        false,
        ctx.schema_version,
        false,
        false,
    )?;
    Ok(Operation::DestructionBatch {
        batch: DestructionBatch {
            recipients: RecipientRef::Battlefield { predicate },
            regeneration,
        },
    })
}

/// Collect sibling `DelayedBoundary` companion abilities for every Lane A
/// `delayed_trigger` node in `effects` (including nodes nested inside control
/// flow wrappers whose lowering preserves `LoweringContext` child paths).
///
/// Each emitted companion uses the exact `ability_id` produced by
/// [`lower_delayed_trigger_with_companion`] at the same `LoweringContext`.
/// Calling this after instruction lowering is derivative-safe because
/// `tokens::register_token` deduplicates identical token addresses.
pub(super) fn collect_delayed_trigger_companions(
    ctx: &LoweringContext<'_>,
    effects: &[Value],
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Vec<AbilityDefinition>> {
    let mut companions = Vec::new();
    for (index, effect) in effects.iter().enumerate() {
        if index > 0
            && super::linked_exile::is_paired_source_departure_return(&effects[index - 1], effect)
        {
            continue;
        }
        let instr_ctx = ctx.for_instruction(index);
        collect_from_effect_value(&instr_ctx, effect, targets, derivatives, &mut companions, 0)?;
    }
    Ok(companions)
}

fn collect_from_effect_value(
    ctx: &LoweringContext<'_>,
    effect: &Value,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    companions: &mut Vec<AbilityDefinition>,
    depth: usize,
) -> LoweringResult<()> {
    if depth > MAX_CHILD_DEPTH {
        return Err(err(format!(
            "delayed_trigger scan exceeds MAX_CHILD_DEPTH ({MAX_CHILD_DEPTH})"
        )));
    }
    let Some(map) = effect.as_object() else {
        return Ok(());
    };
    let Some(op) = map.get("op").and_then(Value::as_str) else {
        return Ok(());
    };
    match op {
        "extra_turn" if map.contains_key("extra_turn_end_step_loss_version") => {
            let Operation::ExtraTurnWithEndStepLoss { ability_id } =
                super::instructions::control_stack_turns::extra_turn::lower_extra_turn_tail(ctx, map, targets, derivatives)?
            else { return Err(err("granted-turn loss lost its delayed companion")); };
            companions.push(AbilityDefinition {
                id: ability_id, kind: AbilityKind::Triggered { event: TriggerEvent::DelayedBoundary },
                instructions: vec![Operation::LoseControllerAtGrantedEndStep],
                targets: vec![], target_groups: vec![], costs: None, modes: vec![],
                mode_count: None, min_modes: None, max_modes: None, allow_repeat_modes: false,
            });
        }
        "choose_attacking_token_destinations" | "populate"
            if op == "choose_attacking_token_destinations"
                || map.get("schema_version").and_then(Value::as_u64) == Some(3) =>
        {
            if op == "populate" {
                super::tokens::populate::lower_populate_with_cleanup(ctx, map, targets)?;
            } else {
                super::tokens::myriad::lower_choose_attacking_token_destinations(ctx, map, targets, derivatives)?;
            }
            companions.push(AbilityDefinition {
                id: companion_ability_id(ctx)?,
                kind: AbilityKind::Triggered { event: TriggerEvent::DelayedBoundary },
                instructions: vec![Operation::ApplyDelayedReferredObject {
                    action: _np_rules_native::game::artifacts::instruction::DelayedFixedObjectAction::SacrificeCreatedTokenGroup,
                }],
                targets: vec![], target_groups: vec![], costs: None, modes: vec![],
                mode_count: None, min_modes: None, max_modes: None, allow_repeat_modes: false,
            });
        }
        "delayed_trigger" => {
            if map.contains_key("fixed_combats_after_main") {
                let _ = lower_fixed_combats_after_main(ctx, map, targets)?;
                if map["fixed_combats_after_main"].as_u64() == Some(4) {
                    companions.push(AbilityDefinition {
                        id: companion_ability_id(ctx)?,
                        kind: AbilityKind::Triggered { event: TriggerEvent::DelayedBoundary },
                        instructions: vec![Operation::UntapControlledCreaturesOnAttack],
                        targets: vec![], target_groups: vec![], costs: None, modes: vec![],
                        mode_count: None, min_modes: None, max_modes: None, allow_repeat_modes: false,
                    });
                }
                return Ok(());
            }
            let lowered = lower_delayed_trigger_with_companion(ctx, map, targets, derivatives)?;
            let companion_targets = match &lowered.schedule {
                Operation::ScheduleDelayedTrigger { timing: DelayedScheduleTiming::SagaCastRider { rider }, .. } =>
                    vec![rider.target()],
                _ => Vec::new(),
            };
            companions.push(AbilityDefinition {
                id: lowered.companion_ability_id,
                kind: AbilityKind::Triggered {
                    event: TriggerEvent::DelayedBoundary,
                },
                targets: companion_targets,
                instructions: lowered.companion_instructions,
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            });
        }
        "reanimate" if map.get("schema_version").and_then(Value::as_u64) == Some(37)
            && map.get("phase").and_then(Value::as_str) == Some("schedule") =>
        {
            use _np_rules_native::game::artifacts::instruction::DelayedFixedObjectAction;
            lower_equipped_death_return_schedule(ctx, map, targets)?;
            companions.push(AbilityDefinition {
                id: companion_ability_id(ctx)?,
                kind: AbilityKind::Triggered { event: TriggerEvent::DelayedBoundary },
                targets: vec![], target_groups: vec![],
                instructions: vec![Operation::ApplyDelayedReferredObject {
                    action: DelayedFixedObjectAction::ReturnDeathArrivalToOwnerBattlefield,
                }],
                costs: None, modes: vec![], mode_count: None, min_modes: None, max_modes: None,
                allow_repeat_modes: false,
            });
        }
        "schedule_fixed_object_action" => {
            if ctx.schema_version >= 6
                && matches!(
                    map.get("timing").and_then(Value::as_str),
                    Some("end_of_combat" | "next_end_step")
                )
                && (scheduled_actions::source_bound_return(ctx, map) || map
                    .get("source")
                    .and_then(Value::as_str)
                    .is_none_or(|src| src == "$source"))
            {
                let timing = map.get("timing").and_then(Value::as_str);
                let companion_op = scheduled_actions::companion_op_for_schedule_fixed_object_action(
                    ctx,
                    map,
                    timing,
                );
                if let Some(op) = companion_op {
                    companions.push(AbilityDefinition {
                        id: companion_ability_id(ctx)?,
                        kind: AbilityKind::Triggered {
                            event: TriggerEvent::DelayedBoundary,
                        },
                        targets: Vec::new(),
                        instructions: vec![op],
                        costs: None,
                        modes: Vec::new(),
                        mode_count: None,
                        min_modes: None,
                        max_modes: None,
                        allow_repeat_modes: false,
                        target_groups: Vec::new(),
                    });
                }
            }
        }
        "sequence" => {
            let items = map
                .get("body")
                .or_else(|| map.get("effects"))
                .and_then(Value::as_array);
            if let Some(items) = items {
                collect_from_child_slice(
                    ctx,
                    InstructionBranch::Sequence,
                    items,
                    targets,
                    derivatives,
                    companions,
                    depth + 1,
                )?;
            }
        }
        "offer_optional_effect" => {
            // `TargetController` optional searches (e.g. Path to Exile) lower to a
            // fixed library search without pushing an InstructionChild.
            if map.get("player").and_then(Value::as_object).is_some() {
                return Ok(());
            }
            if let Some(items) = map.get("effects").and_then(Value::as_array) {
                collect_from_child_slice(
                    ctx,
                    InstructionBranch::Optional,
                    items,
                    targets,
                    derivatives,
                    companions,
                    depth + 1,
                )?;
            }
        }
        "apply_if_public_condition" => {
            if let Some(items) = map.get("effects").and_then(Value::as_array) {
                collect_from_child_slice(
                    ctx,
                    InstructionBranch::Then,
                    items,
                    targets,
                    derivatives,
                    companions,
                    depth + 1,
                )?;
            }
            if let Some(items) = map.get("otherwise_effects").and_then(Value::as_array) {
                collect_from_child_slice(
                    ctx,
                    InstructionBranch::Else,
                    items,
                    targets,
                    derivatives,
                    companions,
                    depth + 1,
                )?;
            }
        }
        "choose_option" => {
            let Some(options) = map.get("options").and_then(Value::as_array) else {
                return Ok(());
            };
            let Some(branches) = map.get("then_by_choice").and_then(Value::as_object) else {
                return Ok(());
            };
            for (option_idx, entry) in options.iter().enumerate() {
                let Some(id) = entry.get("id").and_then(Value::as_str) else {
                    continue;
                };
                let Some(items) = branches.get(id).and_then(Value::as_array) else {
                    continue;
                };
                let Ok(index) = u16::try_from(option_idx) else {
                    return Err(err("`choose_option` option index exceeds u16 range"));
                };
                let branch = InstructionBranch::OptionBranch { index };
                for (item_idx, item) in items.iter().enumerate() {
                    let child_ctx = ctx.with_instruction_child(branch, item_idx);
                    collect_from_effect_value(
                        &child_ctx,
                        item,
                        targets,
                        derivatives,
                        companions,
                        depth + 1,
                    )?;
                }
            }
        }
        "offer_optional_mana_payment" => {
            if map.contains_key("source") || map.contains_key("action") {
                return Ok(());
            }
            if let Some(items) = map
                .get("effects")
                .or_else(|| map.get("then_body"))
                .and_then(Value::as_array)
            {
                collect_from_child_slice(
                    ctx,
                    InstructionBranch::Then,
                    items,
                    targets,
                    derivatives,
                    companions,
                    depth + 1,
                )?;
            }
            if let Some(items) = map
                .get("else_body")
                .or_else(|| map.get("else_effects"))
                .or_else(|| map.get("declined_effects"))
                .and_then(Value::as_array)
            {
                collect_from_child_slice(
                    ctx,
                    InstructionBranch::Else,
                    items,
                    targets,
                    derivatives,
                    companions,
                    depth + 1,
                )?;
            }
        }
        "offer_optional_payment" => {
            for key in [
                "effects",
                "then_body",
                "else_body",
                "else_effects",
                "declined_effects",
            ] {
                if let Some(items) = map.get(key).and_then(Value::as_array) {
                    for item in items {
                        collect_from_effect_value(
                            ctx,
                            item,
                            targets,
                            derivatives,
                            companions,
                            depth + 1,
                        )?;
                    }
                }
            }
        }
        _ => {}
    }
    Ok(())
}

fn collect_from_child_slice(
    ctx: &LoweringContext<'_>,
    branch: InstructionBranch,
    items: &[Value],
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    companions: &mut Vec<AbilityDefinition>,
    depth: usize,
) -> LoweringResult<()> {
    let mut slot = 0usize;
    for (index, item) in items.iter().enumerate() {
        if index > 0
            && super::linked_exile::is_paired_source_departure_return(&items[index - 1], item)
        {
            continue;
        }
        let child_ctx = ctx.with_instruction_child(branch, slot);
        collect_from_effect_value(&child_ctx, item, targets, derivatives, companions, depth)?;
        slot += 1;
    }
    Ok(())
}

pub(super) fn lower_equipped_death_return_schedule(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::instruction::DelayedObjectBinding;
    let error = || err("delayed equipped death return requires its original equipped creature arrival");
    let ability = ctx.current_ability.ok_or_else(error)?;
    if ctx.schema_version < 6 || ctx.instruction_child_depth != 0
        || ctx.current_instruction_index != Some(0) || !targets.is_empty() || ability.target_schema.is_some()
        || ability.active_zone != "battlefield" || ability.event != "creature.dies"
        || ability.effects.len() != 1 || !ability.modes.is_empty()
        || ability.event_condition.as_ref() != Some(&serde_json::json!({
            "field":"attachments","op":"contains_any","value":["$source.ref"],
        }))
        || !["attachment.reference.current_or_lki", "trigger.delayed.fixed_object_action",
            "trigger.event.normalized_zone_change", "trigger.placement.apnap",
            "zone.change.destination_replacement", "zone.composition.destination_result",
            "zone.return.equipped_death_owner_next_end_step"]
            .iter().all(|capability| ability.has_capability(capability))
        || Some(map) != serde_json::json!({
            "op":"reanimate","controller":"$controller","death_battlefield_arrivals":"$context.death_battlefield_arrivals",
            "phase":"schedule","schema_version":37,
        }).as_object()
    {
        return Err(error());
    }
    Ok(Operation::ScheduleDelayedTrigger {
        timing: DelayedScheduleTiming::NextEndStep, ability_id: companion_ability_id(ctx)?,
        bind_source: false, object_binding: Some(DelayedObjectBinding::EquippedCreatureDeathArrival),
    })
}

pub(crate) fn companion_ability_id(ctx: &LoweringContext<'_>) -> LoweringResult<AbilityId> {
    let ability = ctx
        .current_ability
        .ok_or_else(|| err("delayed_trigger requires an active ability context"))?;
    let base = if ability.key.trim().is_empty() {
        ability.ability_id.trim()
    } else {
        ability.key.trim()
    };
    if base.is_empty() {
        return Err(err("delayed_trigger requires a non-empty ability id"));
    }
    let idx = ctx.current_instruction_index.unwrap_or(0);
    let mut id = format!("{base}:delayed:{idx}");
    if let Some(mode) = ctx.current_mode {
        id.push_str(&format!(":m{mode}"));
    }
    let depth = usize::from(ctx.instruction_child_depth).min(MAX_CHILD_DEPTH);
    for child in ctx.instruction_children[..depth].iter().flatten() {
        let tag = match child.branch {
            InstructionBranch::Sequence => "s".to_string(),
            InstructionBranch::Optional => "o".to_string(),
            InstructionBranch::Then => "t".to_string(),
            InstructionBranch::Else => "e".to_string(),
            InstructionBranch::OptionBranch { index } => format!("b{index}"),
        };
        id.push_str(&format!(":{tag}{}", child.slot));
    }
    Ok(id)
}

fn map_has_exact_keys(map: &Map<String, Value>, keys: &[&str]) -> bool {
    map.len() == keys.len() && keys.iter().all(|key| map.contains_key(*key))
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};
    use _np_rules_native::game::artifacts::CardType;

    fn make_ability(key: &str, event: &str, active_zone: &str) -> AbilityIR {
        AbilityIR {
            key: key.to_string(),
            ability_id: key.to_string(),
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            trust_level: "trusted".to_string(),
            coverage: vec!["generated_oracle_ir".to_string()],
            ..AbilityIR::default()
        }
    }

    fn make_ctx<'a>(
        record: &'a CardRecord,
        program: &'a CardProgram,
        ability: &'a AbilityIR,
        schema_version: u16,
        instruction_index: usize,
    ) -> LoweringContext<'a> {
        LoweringContext {
            record,
            program,
            face: None,
            schema_version,
            current_ability: Some(ability),
            current_instruction_index: Some(instruction_index),
            current_mode: None,
            instruction_children: [None; MAX_CHILD_DEPTH],
            instruction_child_depth: 0,
        }
    }

    #[test]
    fn creature_cast_draw_lowers_only_its_explicit_repeating_spell_envelope() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let effect = json!({
            "op":"delayed_trigger", "controller":"$controller", "turn_creature_cast_draw":1
        });
        let mut ability = make_ability("fixture:spell", "resolve", "stack");
        ability.effects = vec![effect.clone()];
        ability.capability_dependencies = vec![
            "trigger.event.normalized_spell_cast".into(), "trigger.placement.apnap".into(),
            "zone.draw.library_to_hand".into(),
        ];
        let ctx = make_ctx(&record, &program, &ability, 6, 0);
        let lower = |effect: &Value, targets: &[TargetRequirement]| {
            lower_delayed_trigger_with_companion(&ctx, effect.as_object().unwrap(), targets, &mut Vec::new())
        };
        let result = lower(&effect, &[]).unwrap();
        assert_eq!(result.companion_ability_id, "fixture:spell:delayed:0");
        assert_eq!(result.companion_instructions, [Operation::Draw { amount: 1 }]);
        assert!(matches!(result.schedule, Operation::ScheduleDelayedTrigger {
            timing: DelayedScheduleTiming::SameTurnCreatureCasts, ..
        }));
        assert!(lower(&effect, &[TargetRequirement::Creature]).is_err());
        let mut other = effect.clone();
        other["controller"] = json!("$opponent");
        assert!(lower(&other, &[]).is_err());
        other = effect;
        other["turn_creature_cast_draw"] = json!(2);
        assert!(lower(&other, &[]).is_err());
    }

    #[test]
    fn upkeep_payment_keeps_colored_cost_and_exact_decline_branch() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let mut ability = make_ability("fixture:spell", "resolve", "stack");
        ability.capability_dependencies = vec![
            "trigger.delayed.fixed_upkeep_payment".into(), "trigger.placement.apnap".into(),
        ];
        let ctx = make_ctx(&record, &program, &ability, 6, 1);
        let mut effect = json!({
            "op":"delayed_trigger","controller":"$controller","source":"$source","once":true,
            "event":"step.begin", "label":"upkeep",
            "condition":{"phase":"beginning","step":"upkeep","player":"controller"},
            "stack":{"label":"upkeep","context":{"dynamic_effects":[{"op":"pay_or_lose","cost":{}}]}}
        });
        let lower = |effect: &Value| lower_delayed_trigger_with_companion(
            &ctx, effect.as_object().unwrap(), &[], &mut Vec::new()
        );
        for (cost, generic, colored) in [
            (json!({"GENERIC":2,"B":1}),2,[0,0,1,0,0,0]),
            (json!({"GENERIC":2,"G":2}),2,[0,0,0,0,2,0]),
            (json!({"GENERIC":3,"U":2}),3,[0,2,0,0,0,0]),
            (json!({"GENERIC":4,"R":1}),4,[0,0,0,1,0,0]),
        ] {
            effect["stack"]["context"]["dynamic_effects"][0]["cost"] = cost;
            let result = lower(&effect).unwrap();
            assert!(matches!(result.schedule, Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::NextOwnUpkeep, bind_source: false,
                object_binding: None, ..
            }));
            assert!(matches!(result.companion_instructions.as_slice(),
                [Operation::OfferOptionalManaPayment {
                    payer: RecipientRef::Controller, price, then_body, else_body
                }] if price.generic == generic && price.colored == colored && then_body.is_empty()
                    && matches!(else_body.as_slice(), [Operation::LoseOnUnpaidUpkeep])));
        }
        for cost in [json!({"U":true,"GENERIC":1}),json!({"X":1,"GENERIC":1}),
            json!({"R":0,"GENERIC":2}),json!({"B":1,"GENERIC":2,"extra":1})] {
            effect["stack"]["context"]["dynamic_effects"][0]["cost"] = cost;
            assert!(lower(&effect).is_err());
        }
        effect["stack"]["context"]["dynamic_effects"][0]["cost"] = json!({"B":1,"GENERIC":2});
        effect["stack"]["context"]["unexpected"] = json!(1);
        assert!(lower(&effect).is_err());
    }

    #[test]
    fn lowers_next_turn_upkeep_draw_slowtrip() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ability = make_ability("ritual:enter", "permanent.enter.self", "battlefield");
        let ctx = make_ctx(&record, &program, &ability, 6, 0);
        let effect = json!({
            "op": "delayed_trigger",
            "event": "step.begin",
            "controller": "$controller",
            "label": "Draw a card at the beginning of the next turn's upkeep.",
            "once": true,
            "condition": {
                "next_turn_after_sequence": "$turn_sequence",
                "phase": "beginning",
                "step": "upkeep"
            },
            "stack": {
                "context": {
                    "dynamic_effects": [
                        {
                            "op": "draw",
                            "player": "$controller",
                            "count": 1,
                            "private": true
                        }
                    ]
                }
            }
        });
        let mut derivatives = Vec::new();
        let lowered = lower_delayed_trigger_with_companion(
            &ctx,
            effect.as_object().unwrap(),
            &[],
            &mut derivatives,
        )
        .unwrap();

        assert_eq!(lowered.companion_ability_id, "ritual:enter:delayed:0");
        assert_eq!(
            lowered.schedule,
            Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::NextAnyUpkeep,
                ability_id: "ritual:enter:delayed:0".to_string(),
                bind_source: false,
                object_binding: None,
            }
        );
        assert_eq!(lowered.companion_instructions, vec![Operation::Draw { amount: 1 }]);
        assert!(derivatives.is_empty());
    }

    #[test]
    fn lowers_next_end_step_token_creation() {
        let mut record = CardRecord::default();
        record.oracle_id = "caterpillar-oracle".to_string();
        let program = CardProgram::default();
        let mut ability = make_ability("caterpillar:activate", "activate", "battlefield");
        ability
            .capability_dependencies
            .push("token.creation.fixed_definition".to_string());
        let ctx = make_ctx(&record, &program, &ability, 6, 0);
        let effect = json!({
            "op": "delayed_trigger",
            "event": "step.begin",
            "controller": "$controller",
            "label": "Create a 1/1 green Insect creature token with flying at the beginning of the next end step.",
            "once": true,
            "condition": {
                "phase": "ending",
                "step": "end_step"
            },
            "stack": {
                "context": {
                    "dynamic_effects": [
                        {
                            "op": "create_token",
                            "controller": "$controller",
                            "name": "Butterfly",
                            "quantity": 1,
                            "characteristics": {
                                "type_line": "Token Creature \u{2014} Insect",
                                "colors": ["G"],
                                "power": "1",
                                "toughness": "1",
                                "literal_token_name_version": 1,
                                "keywords": ["flying"]
                            }
                        }
                    ]
                }
            }
        });
        let mut derivatives = Vec::new();
        let lowered = lower_delayed_trigger_with_companion(
            &ctx,
            effect.as_object().unwrap(),
            &[],
            &mut derivatives,
        )
        .unwrap();

        assert_eq!(
            lowered.schedule,
            Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::NextEndStep,
                ability_id: "caterpillar:activate:delayed:0".to_string(),
                bind_source: false,
                object_binding: None,
            }
        );
        assert!(matches!(
            lowered.companion_instructions.as_slice(),
            [Operation::CreateToken { count: 1, .. }]
        ));
        assert_eq!(derivatives.len(), 1);
        assert_eq!(derivatives[0].parent_ability, lowered.companion_ability_id);
        assert_eq!(
            derivatives[0].id,
            format!("token:{}:0", lowered.companion_ability_id)
        );
    }

    #[test]
    fn lowers_bearer_of_the_heavens_destroy_all() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ability = make_ability("bearer:dies", "creature.dies.self", "battlefield");
        let ctx = make_ctx(&record, &program, &ability, 6, 0);
        let effect = json!({
            "op": "delayed_trigger",
            "event": "step.begin",
            "controller": "$controller",
            "label": "Destroy all permanents at the beginning of the next end step.",
            "once": true,
            "next_end_step_destruction_version": 1,
            "source_binding": "$context.targeting_source_characteristics",
            "condition": {
                "phase": "ending",
                "step": "end_step"
            },
            "stack": {
                "context": {
                    "dynamic_effects": [
                        {
                            "op": "destroy_all",
                            "source": null,
                            "set": {
                                "controller_relation": "any",
                                "exclude_source": false,
                                "target_controller": null,
                                "query": {}
                            }
                        }
                    ]
                }
            }
        });
        let mut derivatives = Vec::new();
        let lowered = lower_delayed_trigger_with_companion(
            &ctx,
            effect.as_object().unwrap(),
            &[],
            &mut derivatives,
        )
        .unwrap();

        assert_eq!(
            lowered.schedule,
            Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::NextEndStep,
                ability_id: "bearer:dies:delayed:0".to_string(),
                bind_source: false,
                object_binding: None,
            }
        );
        match lowered.companion_instructions.as_slice() {
            [Operation::DestructionBatch { batch }] => {
                assert_eq!(batch.regeneration, RegenerationPolicy::Allowed);
                match &batch.recipients {
                    RecipientRef::Battlefield { predicate } => {
                        assert!(predicate.zones.contains(&Zone::Battlefield));
                        assert!(!predicate.types_all.contains(&CardType::Instant));
                    }
                    other => panic!("expected Battlefield recipient, got {other:?}"),
                }
            }
            other => panic!("expected DestructionBatch, got {other:?}"),
        }
        assert!(derivatives.is_empty());
    }


    #[test]
    fn own_main_combat_pair_registers_one_untap_companion() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let mut ability = make_ability("test:entry", "permanent.enter.self", "battlefield");
        ability.coverage.push("intervening_condition".into());
        let effect = json!({"op":"delayed_trigger","fixed_combats_after_main":4});
        let ctx = make_ctx(&record, &program, &ability, 6, 0);
        assert!(lower_fixed_combats_after_main(&ctx, effect.as_object().unwrap(), &[]).is_err());
        ability.event_condition = Some(json!({"all":[
            {"field":"controller","op":"eq","value":"$source.controller"},
            {"field":"own_main_phase_for_combat","op":"eq","value":true}
        ]}));
        let ctx = make_ctx(&record, &program, &ability, 6, 0);
        let op = lower_fixed_combats_after_main(&ctx, effect.as_object().unwrap(), &[]).unwrap();
        let companions = collect_delayed_trigger_companions(&ctx, &[effect], &[], &mut vec![]).unwrap();
        assert_eq!(companions.len(), 1);
        assert_eq!(companions[0].instructions, vec![Operation::UntapControlledCreaturesOnAttack]);
        let Operation::Sequence { body } = op else { panic!("expected phase pair and delay"); };
        assert!(matches!(body.as_slice(), [Operation::ScheduleExtraCombat { plan: ExtraCombatPlan {
            untap: ExtraCombatUntapScope::None, phase_mode: ExtraCombatPhaseMode::CombatAndMainAfterOwnMain, ..
        }}, Operation::ScheduleDelayedTrigger {
            timing: DelayedScheduleTiming::SameTurnNextAttack, ability_id, ..
        }] if ability_id == &companions[0].id));
    }

    #[test]
    fn lowers_closed_fixed_combats_after_main_codes() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ability = make_ability("spell:resolve", "resolve", "stack");
        let ctx_v6 = make_ctx(&record, &program, &ability, 6, 0);
        let ctx_v5 = make_ctx(&record, &program, &ability, 5, 0);
        let cases = [
            (
                1,
                ExtraCombatUntapScope::None,
                ExtraCombatPhaseMode::TwoCombatsAfterMainUntapTurnAttackersEachCombat,
            ),
            (
                2,
                ExtraCombatUntapScope::TurnAttackers,
                ExtraCombatPhaseMode::CombatAndMainAfterMain,
            ),
            (
                3,
                ExtraCombatUntapScope::ControlledTurnAttackers,
                ExtraCombatPhaseMode::CombatAndMainAfterOwnMain,
            ),
            (
                5,
                ExtraCombatUntapScope::ControlledCreatures,
                ExtraCombatPhaseMode::OneCombatAfterOwnMain,
            ),
            (
                7,
                ExtraCombatUntapScope::None,
                ExtraCombatPhaseMode::CombatAndMainAfterFirstPostcombatMainUntapTurnAttackers,
            ),
        ];
        for (code, untap, phase_mode) in cases {
            let node = json!({
                "op": "delayed_trigger",
                "fixed_combats_after_main": code
            });
            let op = lower_delayed_trigger(&ctx_v6, node.as_object().unwrap(), &[], &mut Vec::new())
                .unwrap_or_else(|e| panic!("code {code}: {}", e.message));
            assert_eq!(
                op,
                Operation::ScheduleExtraCombat {
                    plan: ExtraCombatPlan {
                        untap,
                        phase_mode,
                        rider: ExtraCombatRider::None,
                    }
                }
            );
            assert!(
                lower_delayed_trigger(&ctx_v5, node.as_object().unwrap(), &[], &mut Vec::new())
                    .is_err()
            );
            let companions = collect_delayed_trigger_companions(
                &ctx_v6,
                std::slice::from_ref(&node),
                &[],
                &mut Vec::new(),
            )
            .unwrap_or_else(|e| panic!("companions code {code}: {}", e.message));
            assert!(companions.is_empty());
        }
        // Unknown code and extra keys fail closed.
        let bad = json!({ "op": "delayed_trigger", "fixed_combats_after_main": 99 });
        assert!(lower_delayed_trigger(&ctx_v6, bad.as_object().unwrap(), &[], &mut Vec::new()).is_err());
        assert!(
            collect_delayed_trigger_companions(
                &ctx_v6,
                std::slice::from_ref(&bad),
                &[],
                &mut Vec::new(),
            )
            .is_err()
        );
        let extra = json!({ "op": "delayed_trigger", "fixed_combats_after_main": 2, "extra": true });
        assert!(lower_delayed_trigger(&ctx_v6, extra.as_object().unwrap(), &[], &mut Vec::new()).is_err());
        assert!(
            collect_delayed_trigger_companions(
                &ctx_v6,
                std::slice::from_ref(&extra),
                &[],
                &mut Vec::new(),
            )
            .is_err()
        );
    }

    #[test]
    fn rejects_deferred_watchers_and_non_v6() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ability = make_ability("spell:resolve", "resolve", "stack");
        let ctx_v6 = make_ctx(&record, &program, &ability, 6, 0);
        let ctx_v5 = make_ctx(&record, &program, &ability, 5, 0);

        let slowtrip = json!({
            "op": "delayed_trigger",
            "event": "step.begin",
            "controller": "$controller",
            "label": "slowtrip",
            "once": true,
            "condition": {
                "next_turn_after_sequence": "$turn_sequence",
                "phase": "beginning",
                "step": "upkeep"
            },
            "stack": { "context": { "dynamic_effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }] } }
        });
        assert!(
            lower_delayed_trigger(&ctx_v5, slowtrip.as_object().unwrap(), &[], &mut Vec::new())
                .is_err()
        );

        for (label, extra_key) in [
            ("next_cast_copy", "next_cast_copy"),
            ("received_damage_watch", "received_damage_watch"),
            ("turn_creature_cast_draw", "turn_creature_cast_draw"),
            ("exile_count_reveal_v1", "exile_count_reveal_v1"),
            (
                "same_turn_life_gain_opponent_loss",
                "same_turn_life_gain_opponent_loss",
            ),
            ("watched_combat_damage_draw", "watched_combat_damage_draw"),
            (
                "combat_damage_controller_reflection_version",
                "combat_damage_controller_reflection_version",
            ),
            (
                "grouped_controlled_combat_monarch",
                "grouped_controlled_combat_monarch",
            ),
            ("watched_attack_on_monarch", "watched_attack_on_monarch"),
            (
                "next_end_step_land_untap_version",
                "next_end_step_land_untap_version",
            ),
            ("next_creature_cast_haste", "next_creature_cast_haste"),
            (
                "next_creature_cast_entry_counter",
                "next_creature_cast_entry_counter",
            ),
            (
                "eot_subtype_combat_damage_version",
                "eot_subtype_combat_damage_version",
            ),
            (
                "opposing_creature_death_monarch",
                "opposing_creature_death_monarch",
            ),
            ("declared_combat_counter", "declared_combat_counter"),
            (
                "controlled_opponent_combat_token",
                "controlled_opponent_combat_token",
            ),
            (
                "linked_power_toughness_exile",
                "linked_power_toughness_exile",
            ),
        ] {
            let mut obj = slowtrip.as_object().unwrap().clone();
            obj.insert(extra_key.to_string(), json!(1));
            let err = lower_delayed_trigger(&ctx_v6, &obj, &[], &mut Vec::new()).unwrap_err();
            if label == "turn_creature_cast_draw" {
                assert_eq!(
                    err.message,
                    "turn_creature_cast_draw requires its closed untargeted spell",
                );
            } else {
                assert!(
                    err.message.contains("deferred"),
                    "expected deferred error for {label}, got: {}",
                    err.message
                );
            }
        }

        use _np_rules_native::game::artifacts::cast_watch::SagaCastRider;
        for (key, chapter, rider) in [
            ("same_turn_noncreature_keyword", 3, SagaCastRider::DoubleStrike),
            ("same_turn_spell_cast_counter", 2, SagaCastRider::Counter),
            ("same_turn_spell_cast_counter", 3, SagaCastRider::Counter),
        ] {
            let mut invalid = slowtrip.as_object().unwrap().clone();
            invalid.insert(key.into(), json!(1));
            assert_eq!(
                lower_delayed_trigger(&ctx_v6, &invalid, &[], &mut Vec::new())
                    .unwrap_err().message,
                "recurring cast rider requires its exact untargeted Saga chapter",
            );

            let mut exact = json!({"op": "delayed_trigger", "controller": "$controller"});
            exact[key] = json!(1);
            let mut ability = make_ability("saga-rider", &format!("saga.chapter.{chapter}"), "battlefield");
            ability.capability_dependencies = [
                rider.capability(), "counter.producer.saga_lore", "trigger.event.normalized_spell_cast",
                "trigger.placement.apnap", "target.revalidate_resolution",
            ].map(str::to_owned).to_vec();
            ability.effects = vec![exact.clone()];
            let lower = |ability: &AbilityIR, node: &Value| {
                let ctx = make_ctx(&record, &program, ability, 6, 0);
                lower_delayed_trigger_with_companion(&ctx, node.as_object().unwrap(), &[], &mut Vec::new())
            };
            let lowered = lower(&ability, &exact).unwrap();
            assert_eq!(lowered.schedule, Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::SagaCastRider { rider },
                ability_id: "saga-rider:delayed:0".into(),
                bind_source: false,
                object_binding: None,
            });
            assert_eq!(lowered.companion_instructions, vec![rider.effect()]);
            let mut changed_controller = exact.clone();
            changed_controller["controller"] = json!("$opponent");
            let mut wrong_controller = ability.clone();
            wrong_controller.effects = vec![changed_controller.clone()];
            assert_eq!(lower(&wrong_controller, &changed_controller).unwrap_err().message,
                "recurring cast rider requires its exact untargeted Saga chapter");
            ability.event = "saga.chapter.1".into();
            assert_eq!(lower(&ability, &exact).unwrap_err().message,
                "recurring cast rider requires its exact untargeted Saga chapter");
        }

        // Missing capability, missing stack label and a string cost remain invalid.
        let pact = json!({
            "op": "delayed_trigger",
            "event": "step.begin",
            "controller": "$controller",
            "label": "pact",
            "once": true,
            "source": "$source",
            "condition": {
                "player": "controller",
                "phase": "beginning",
                "step": "upkeep"
            },
            "stack": { "context": { "dynamic_effects": [{ "op": "pay_or_lose", "cost": "{3}{U}{U}" }] } }
        });
        let pact_err =
            lower_delayed_trigger(&ctx_v6, pact.as_object().unwrap(), &[], &mut Vec::new())
                .unwrap_err();
        assert!(
            pact_err.message.contains("pay_or_lose"),
            "expected explicit Pact pay_or_lose diagnostic, got: {}",
            pact_err.message
        );
    }

    #[test]
    fn heal_shape_emits_delayed_boundary_companion_and_validates_v6() {
        use crate::lowering::input::FaceIR;
        use crate::lowering::{CardStatus, lower_card_record};
        use _np_rules_native::game::artifacts::{
            CapabilityProfile, projection::validate_lowered_card_for_profile,
        };

        let oracle_id = "00000000-0000-0000-0000-000000000042";
        let record = CardRecord {
            oracle_id: oracle_id.to_string(),
            name: "Delayed Cantrip Sample".to_string(),
            layout: "normal".to_string(),
            type_line: "Instant".to_string(),
            mana_cost: Some("{W}".to_string()),
            colors: vec!["W".to_string()],
            color_identity: vec!["W".to_string()],
            oracle_text: "Draw a card at the beginning of the next turn's upkeep.".to_string(),
            commander_legal: true,
            ..CardRecord::default()
        };
        let ability = AbilityIR {
            key: format!("{oracle_id}:resolve:front:n1"),
            ability_id: format!("{oracle_id}:resolve:front:n1"),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects: vec![json!({
                "op": "delayed_trigger",
                "event": "step.begin",
                "controller": "$controller",
                "label": "Draw a card at the beginning of the next turn's upkeep.",
                "once": true,
                "condition": {
                    "next_turn_after_sequence": "$turn_sequence",
                    "phase": "beginning",
                    "step": "upkeep"
                },
                "stack": {
                    "context": {
                        "dynamic_effects": [
                            {
                                "op": "draw",
                                "player": "$controller",
                                "count": 1,
                                "private": true
                            }
                        ]
                    }
                }
            })],
            provenance: json!({ "face_id": "front" }),
            ..AbilityIR::default()
        };
        let program = CardProgram {
            oracle_id: oracle_id.to_string(),
            trust_level: "trusted".to_string(),
            abilities: vec![ability],
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                name: "Delayed Cantrip Sample".to_string(),
                type_line: "Instant".to_string(),
                mana_cost: Some("{W}".to_string()),
                oracle_text: "Draw a card at the beginning of the next turn's upkeep.".to_string(),
                ..FaceIR::default()
            }],
            oracle_source_hash: "a".repeat(64),
            rulings_source_hash: "b".repeat(64),
            fingerprint: "c".repeat(64),
            ..CardProgram::default()
        };

        let projection = lower_card_record(&record, &program, 6);
        assert_eq!(
            projection.status,
            CardStatus::Lowered,
            "expected Lowered, got {:?}: {:?}",
            projection.status,
            projection.card_issue
        );
        let card = projection.card.expect("card definition");
        assert_eq!(card.abilities.len(), 2);

        let expected_companion_id = format!("{oracle_id}:resolve:front:n1:delayed:0");
        assert_eq!(card.abilities[0].kind, AbilityKind::Spell);
        assert_eq!(
            card.abilities[0].instructions,
            vec![Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::NextAnyUpkeep,
                ability_id: expected_companion_id.clone(),
                bind_source: false,
                object_binding: None,
            }]
        );
        assert_eq!(card.abilities[1].id, expected_companion_id);
        assert_eq!(
            card.abilities[1].kind,
            AbilityKind::Triggered {
                event: TriggerEvent::DelayedBoundary,
            }
        );
        assert!(card.abilities[1].targets.is_empty());
        assert!(card.abilities[1].costs.is_none());
        assert!(card.abilities[1].modes.is_empty());
        assert_eq!(
            card.abilities[1].instructions,
            vec![Operation::Draw { amount: 1 }]
        );

        let validation = validate_lowered_card_for_profile(
            &card,
            &projection.derivatives,
            6,
            CapabilityProfile::CommanderReview,
        );
        assert!(
            validation.is_ok(),
            "expected v6 validation to succeed, got: {:?}",
            validation.err()
        );
    }

    #[test]
    fn destruction_accepts_regeneration_prohibited_and_rejects_adjacent_shapes() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ability = make_ability("bearer:dies", "creature.dies.self", "battlefield");
        let ctx = make_ctx(&record, &program, &ability, 6, 0);

        let valid_no_regen = json!({
            "op": "delayed_trigger",
            "event": "step.begin",
            "controller": "$controller",
            "label": "Destroy all permanents at the beginning of the next end step. They can't be regenerated.",
            "once": true,
            "next_end_step_destruction_version": 1,
            "source_binding": "$context.targeting_source_characteristics",
            "condition": {
                "phase": "ending",
                "step": "end_step"
            },
            "stack": {
                "context": {
                    "dynamic_effects": [
                        {
                            "op": "destroy_all",
                            "source": null,
                            "regeneration_prohibited": true,
                            "set": {
                                "controller_relation": "any",
                                "exclude_source": false,
                                "target_controller": null,
                                "query": {}
                            }
                        }
                    ]
                }
            }
        });
        let lowered = lower_delayed_trigger_with_companion(
            &ctx,
            valid_no_regen.as_object().unwrap(),
            &[],
            &mut Vec::new(),
        )
        .unwrap();
        match lowered.companion_instructions.as_slice() {
            [Operation::DestructionBatch { batch }] => {
                assert_eq!(batch.regeneration, RegenerationPolicy::Prohibited);
            }
            other => panic!("expected DestructionBatch, got {other:?}"),
        }

        // Adjacent reject: non-null source on inner destroy_all.
        let mut non_null_source = valid_no_regen.clone();
        non_null_source["stack"]["context"]["dynamic_effects"][0]["source"] = json!("$source");
        assert!(
            lower_delayed_trigger_with_companion(
                &ctx,
                non_null_source.as_object().unwrap(),
                &[],
                &mut Vec::new(),
            )
            .is_err()
        );

        // Adjacent reject: exclude_source true.
        let mut exclude_source = valid_no_regen.clone();
        exclude_source["stack"]["context"]["dynamic_effects"][0]["set"]["exclude_source"] =
            json!(true);
        assert!(
            lower_delayed_trigger_with_companion(
                &ctx,
                exclude_source.as_object().unwrap(),
                &[],
                &mut Vec::new(),
            )
            .is_err()
        );

        // Adjacent reject: wrong source_binding.
        let mut bad_binding = valid_no_regen;
        bad_binding["source_binding"] = json!("$source");
        assert!(
            lower_delayed_trigger_with_companion(
                &ctx,
                bad_binding.as_object().unwrap(),
                &[],
                &mut Vec::new(),
            )
            .is_err()
        );

        // Adjacent reject: upkeep slowtrip drawing 2 cards.
        let two_draw = json!({
            "op": "delayed_trigger",
            "event": "step.begin",
            "controller": "$controller",
            "label": "Draw two cards at the beginning of the next turn's upkeep.",
            "once": true,
            "condition": {
                "next_turn_after_sequence": "$turn_sequence",
                "phase": "beginning",
                "step": "upkeep"
            },
            "stack": {
                "context": {
                    "dynamic_effects": [
                        { "op": "draw", "player": "$controller", "count": 2, "private": true }
                    ]
                }
            }
        });
        assert!(
            lower_delayed_trigger_with_companion(
                &ctx,
                two_draw.as_object().unwrap(),
                &[],
                &mut Vec::new(),
            )
            .is_err()
        );

        // Adjacent reject: end-step non-create_token dynamic effect.
        let end_step_draw = json!({
            "op": "delayed_trigger",
            "event": "step.begin",
            "controller": "$controller",
            "label": "Draw a card at the beginning of the next end step.",
            "once": true,
            "condition": {
                "phase": "ending",
                "step": "end_step"
            },
            "stack": {
                "context": {
                    "dynamic_effects": [
                        { "op": "draw", "player": "$controller", "count": 1, "private": true }
                    ]
                }
            }
        });
        assert!(
            lower_delayed_trigger_with_companion(
                &ctx,
                end_step_draw.as_object().unwrap(),
                &[],
                &mut Vec::new(),
            )
            .is_err()
        );
    }

    #[test]
    fn ordinary_populate_has_no_delayed_companion_and_incomplete_cleanup_is_denied() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ability = make_ability("populate", "resolve", "stack");
        let ctx = make_ctx(&record, &program, &ability, 6, 0);
        let mut derivatives = Vec::new();
        let normal = [json!({"op": "populate", "player": "$controller"})];
        assert!(collect_delayed_trigger_companions(&ctx, &normal, &[], &mut derivatives)
            .unwrap().is_empty());
        let incomplete = [json!({"op": "populate", "schema_version": 3})];
        assert!(collect_delayed_trigger_companions(&ctx, &incomplete, &[], &mut derivatives)
            .is_err());
        assert!(derivatives.is_empty());
    }

    #[test]
    fn collects_next_end_step_fixed_object_action_companions() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ability = make_ability("delayed:fixed", "resolve", "stack");
        let ctx = make_ctx(&record, &program, &ability, 6, 0);
        let effects = vec![
            json!({
                "op": "schedule_fixed_object_action",
                "timing": "next_end_step",
                "object": "$source",
                "action": "bounce"
            }),
            json!({
                "op": "schedule_fixed_object_action",
                "timing": "next_end_step",
                "object": "$source.zone_object",
                "action": "sacrifice"
            }),
        ];
        let companions =
            collect_delayed_trigger_companions(&ctx, &effects, &[], &mut Vec::new()).unwrap();
        assert_eq!(companions.len(), 2);
        assert_eq!(
            companions[0].kind,
            AbilityKind::Triggered {
                event: TriggerEvent::DelayedBoundary,
            }
        );
        assert_eq!(
            companions[0].instructions,
            vec![Operation::MoveSourceToOwnerZone {
                destination: Zone::Hand,
                position: None,
            }]
        );
        assert_eq!(
            companions[1].kind,
            AbilityKind::Triggered {
                event: TriggerEvent::DelayedBoundary,
            }
        );
        assert_eq!(companions[1].instructions, vec![Operation::SacrificeSource]);
    }

    #[test]
    fn collects_end_of_combat_remove_counters_companion_and_rejects_invalid() {
        use _np_rules_native::game::artifacts::instruction::CounterKind;

        let record = CardRecord::default();
        let program = CardProgram::default();
        let ability = make_ability("clockwork:combat", "combat.end", "battlefield");
        let ctx = make_ctx(&record, &program, &ability, 6, 0);
        let effects = vec![
            json!({
                "op": "schedule_fixed_object_action",
                "schema_version": 2,
                "action": "remove_counters",
                "amount": 1,
                "counter": "+1/+1",
                "object": "$source.zone_object",
                "source": "$source",
                "timing": "end_of_combat"
            }),
            json!({
                "op": "schedule_fixed_object_action",
                "schema_version": 2,
                "action": "remove_counters",
                "amount": 1,
                "counter": "+1/+1",
                "object": "$source.zone_object",
                "source": "$source",
                "timing": "next_end_step"
            }),
            json!({
                "op": "schedule_fixed_object_action",
                "schema_version": 2,
                "action": "remove_counters",
                "amount": 0,
                "counter": "+1/+1",
                "object": "$source.zone_object",
                "source": "$source",
                "timing": "end_of_combat"
            }),
            json!({
                "op": "schedule_fixed_object_action",
                "schema_version": 2,
                "action": "remove_counters",
                "amount": 1,
                "counter": "nonexistent_counter_xyz",
                "object": "$source.zone_object",
                "source": "$source",
                "timing": "end_of_combat"
            }),
            json!({
                "op": "schedule_fixed_object_action",
                "schema_version": 2,
                "action": "remove_counters",
                "amount": 1,
                "counter": "+1/+1",
                "object": "$event.damaged_permanent",
                "source": "$source",
                "timing": "end_of_combat"
            }),
        ];
        let companions =
            collect_delayed_trigger_companions(&ctx, &effects, &[], &mut Vec::new()).unwrap();
        assert_eq!(companions.len(), 1);
        assert_eq!(companions[0].id, "clockwork:combat:delayed:0");
        assert_eq!(
            companions[0].kind,
            AbilityKind::Triggered {
                event: TriggerEvent::DelayedBoundary,
            }
        );
        assert_eq!(
            companions[0].instructions,
            vec![Operation::RemoveCounters {
                target: None,
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
            }]
        );
    }

    #[test]
    fn parses_all_closed_next_cast_copy_shapes() {
        let cases = [
            (
                json!({
                    "op": "delayed_trigger",
                    "controller": "$controller",
                    "next_cast_copy": {
                        "schema_version": 1,
                        "scope": "instant_or_sorcery",
                        "maximum_mana_value": null,
                        "copies": 1
                    }
                }),
                NextCastCopySpec {
                    scope: NextCastCopyScope::InstantOrSorcery,
                    maximum_mana_value: None,
                    copies: NextCastCopyCount::Fixed(1),
                    schema_version: 1,
                },
            ),
            (
                json!({
                    "op": "delayed_trigger",
                    "controller": "$controller",
                    "next_cast_copy": {
                        "schema_version": 1,
                        "scope": "instant_or_sorcery",
                        "maximum_mana_value": null,
                        "copies": 2
                    }
                }),
                NextCastCopySpec {
                    scope: NextCastCopyScope::InstantOrSorcery,
                    maximum_mana_value: None,
                    copies: NextCastCopyCount::Fixed(2),
                    schema_version: 1,
                },
            ),
            (
                json!({
                    "op": "delayed_trigger",
                    "controller": "$controller",
                    "next_cast_copy": {
                        "schema_version": 1,
                        "scope": "instant_or_sorcery",
                        "maximum_mana_value": 4,
                        "copies": 1
                    }
                }),
                NextCastCopySpec {
                    scope: NextCastCopyScope::InstantOrSorcery,
                    maximum_mana_value: Some(4),
                    copies: NextCastCopyCount::Fixed(1),
                    schema_version: 1,
                },
            ),
            (
                json!({
                    "op": "delayed_trigger",
                    "controller": "$controller",
                    "next_cast_copy": {
                        "schema_version": 1,
                        "scope": "lesson",
                        "maximum_mana_value": null,
                        "copies": 1
                    }
                }),
                NextCastCopySpec {
                    scope: NextCastCopyScope::Lesson,
                    maximum_mana_value: None,
                    copies: NextCastCopyCount::Fixed(1),
                    schema_version: 1,
                },
            ),
            (
                json!({
                    "op": "delayed_trigger",
                    "controller": "$controller",
                    "next_cast_copy": {
                        "schema_version": 1,
                        "scope": "any",
                        "maximum_mana_value": null,
                        "copies": 1
                    }
                }),
                NextCastCopySpec {
                    scope: NextCastCopyScope::Any,
                    maximum_mana_value: None,
                    copies: NextCastCopyCount::Fixed(1),
                    schema_version: 1,
                },
            ),
            (
                json!({
                    "op": "delayed_trigger",
                    "controller": "$controller",
                    "next_cast_copy": {
                        "schema_version": 1,
                        "scope": "any",
                        "maximum_mana_value": 0,
                        "copies": 1
                    }
                }),
                NextCastCopySpec {
                    scope: NextCastCopyScope::Any,
                    maximum_mana_value: Some(0),
                    copies: NextCastCopyCount::Fixed(1),
                    schema_version: 1,
                },
            ),
            (
                json!({
                    "op": "delayed_trigger",
                    "controller": "$controller",
                    "next_cast_copy": {
                        "schema_version": 2,
                        "scope": "instant_or_sorcery",
                        "maximum_mana_value": null,
                        "copies": "controller_commander_cast_count"
                    }
                }),
                NextCastCopySpec {
                    scope: NextCastCopyScope::InstantOrSorcery,
                    maximum_mana_value: None,
                    copies: NextCastCopyCount::CommanderCastCount,
                    schema_version: 2,
                },
            ),
        ];

        for (payload, expected) in cases {
            let parsed = parse_next_cast_copy(payload.as_object().unwrap()).unwrap();
            assert_eq!(parsed, expected);
        }
    }

    #[test]
    fn rejects_malformed_next_cast_copy_and_preserves_v6_gate() {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ability = make_ability("copy:spell", "resolve", "stack");
        let ctx_v5 = make_ctx(&record, &program, &ability, 5, 0);
        let ctx_v6 = make_ctx(&record, &program, &ability, 6, 0);

        let valid_v1 = json!({
            "op": "delayed_trigger",
            "controller": "$controller",
            "next_cast_copy": {
                "schema_version": 1,
                "scope": "instant_or_sorcery",
                "maximum_mana_value": null,
                "copies": 1
            }
        });
        let valid_v2 = json!({
            "op": "delayed_trigger",
            "controller": "$controller",
            "next_cast_copy": {
                "schema_version": 2,
                "scope": "instant_or_sorcery",
                "maximum_mana_value": null,
                "copies": "controller_commander_cast_count"
            }
        });

        let v5_err = lower_delayed_trigger(&ctx_v5, valid_v1.as_object().unwrap(), &[], &mut Vec::new())
            .unwrap_err();
        assert!(
            v5_err.message.contains("requires schema version 6+"),
            "unexpected v5 error: {}",
            v5_err.message
        );

        let v1_lowered = lower_delayed_trigger_with_companion(
            &ctx_v6,
            valid_v1.as_object().unwrap(),
            &[],
            &mut Vec::new(),
        )
        .expect("v1 next_cast_copy should lower on schema v6");
        assert_eq!(
            v1_lowered.schedule,
            Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::SameTurnNextSpellCast {
                    scope: NextCastSpellScope::InstantOrSorcery,
                    maximum_mana_value: None,
                },
                ability_id: "copy:spell:delayed:0".to_string(),
                bind_source: false,
                object_binding: None,
            }
        );
        assert_eq!(
            v1_lowered.companion_instructions,
            vec![Operation::CopyStackItem {
                source: StackCopySource::EventSpellCopySource,
                target_mode: StackCopyTargetMode::Retarget,
            }]
        );

        let cerberus_iii = json!({
            "op": "delayed_trigger",
            "controller": "$controller",
            "next_cast_copy": {
                "schema_version": 1,
                "scope": "instant_or_sorcery",
                "maximum_mana_value": null,
                "copies": 2
            }
        });
        let cerberus_lowered = lower_delayed_trigger_with_companion(
            &ctx_v6,
            cerberus_iii.as_object().unwrap(),
            &[],
            &mut Vec::new(),
        )
        .unwrap();
        assert_eq!(cerberus_lowered.companion_instructions.len(), 2);

        let najal_attack = vec![json!({
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "cost": { "GENERIC": 2, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0 },
            "effects": [valid_v1.clone()]
        })];
        let najal_companions =
            collect_delayed_trigger_companions(&ctx_v6, &najal_attack, &[], &mut Vec::new())
                .unwrap();
        assert_eq!(najal_companions.len(), 1);
        assert_eq!(najal_companions[0].id, "copy:spell:delayed:0:t0");
        assert_eq!(najal_companions[0].instructions.len(), 1);

        let v2_err = lower_delayed_trigger(&ctx_v6, valid_v2.as_object().unwrap(), &[], &mut Vec::new())
            .unwrap_err();
        assert!(
            v2_err.message.contains("next_cast_copy")
                && v2_err.message.contains("deferred")
                && v2_err.message.contains("commander-cast-count"),
            "unexpected v2 fail-closed error: {}",
            v2_err.message
        );

        let malformed_cases = [
            // Extra envelope key.
            json!({
                "op": "delayed_trigger",
                "controller": "$controller",
                "once": true,
                "next_cast_copy": { "schema_version": 1, "scope": "any", "maximum_mana_value": null, "copies": 1 }
            }),
            // Wrong controller.
            json!({
                "op": "delayed_trigger",
                "controller": "$opponent",
                "next_cast_copy": { "schema_version": 1, "scope": "any", "maximum_mana_value": null, "copies": 1 }
            }),
            // Non-object spec.
            json!({
                "op": "delayed_trigger",
                "controller": "$controller",
                "next_cast_copy": 1
            }),
            // Missing field in spec.
            json!({
                "op": "delayed_trigger",
                "controller": "$controller",
                "next_cast_copy": { "schema_version": 1, "scope": "any", "copies": 1 }
            }),
            // Extra field in spec.
            json!({
                "op": "delayed_trigger",
                "controller": "$controller",
                "next_cast_copy": { "schema_version": 1, "scope": "any", "maximum_mana_value": null, "copies": 1, "extra": true }
            }),
            // Unsupported schema_version.
            json!({
                "op": "delayed_trigger",
                "controller": "$controller",
                "next_cast_copy": { "schema_version": 3, "scope": "any", "maximum_mana_value": null, "copies": 1 }
            }),
            // Non-integer schema_version.
            json!({
                "op": "delayed_trigger",
                "controller": "$controller",
                "next_cast_copy": { "schema_version": 1.0, "scope": "any", "maximum_mana_value": null, "copies": 1 }
            }),
            // Unsupported scope.
            json!({
                "op": "delayed_trigger",
                "controller": "$controller",
                "next_cast_copy": { "schema_version": 1, "scope": "creature", "maximum_mana_value": null, "copies": 1 }
            }),
            // Negative / non-integer maximum_mana_value.
            json!({
                "op": "delayed_trigger",
                "controller": "$controller",
                "next_cast_copy": { "schema_version": 1, "scope": "any", "maximum_mana_value": -1, "copies": 1 }
            }),
            json!({
                "op": "delayed_trigger",
                "controller": "$controller",
                "next_cast_copy": { "schema_version": 1, "scope": "any", "maximum_mana_value": "4", "copies": 1 }
            }),
            json!({
                "op": "delayed_trigger",
                "controller": "$controller",
                "next_cast_copy": { "schema_version": 1, "scope": "any", "maximum_mana_value": 4.0, "copies": 1 }
            }),
            // Out-of-range or non-integer v1 copies.
            json!({
                "op": "delayed_trigger",
                "controller": "$controller",
                "next_cast_copy": { "schema_version": 1, "scope": "instant_or_sorcery", "maximum_mana_value": null, "copies": 0 }
            }),
            json!({
                "op": "delayed_trigger",
                "controller": "$controller",
                "next_cast_copy": { "schema_version": 1, "scope": "instant_or_sorcery", "maximum_mana_value": null, "copies": 3 }
            }),
            json!({
                "op": "delayed_trigger",
                "controller": "$controller",
                "next_cast_copy": { "schema_version": 1, "scope": "instant_or_sorcery", "maximum_mana_value": null, "copies": "controller_commander_cast_count" }
            }),
            json!({
                "op": "delayed_trigger",
                "controller": "$controller",
                "next_cast_copy": { "schema_version": 1, "scope": "instant_or_sorcery", "maximum_mana_value": null, "copies": true }
            }),
            // v2 scope/max_mv/copies violations.
            json!({
                "op": "delayed_trigger",
                "controller": "$controller",
                "next_cast_copy": { "schema_version": 2, "scope": "lesson", "maximum_mana_value": null, "copies": "controller_commander_cast_count" }
            }),
            json!({
                "op": "delayed_trigger",
                "controller": "$controller",
                "next_cast_copy": { "schema_version": 2, "scope": "instant_or_sorcery", "maximum_mana_value": 4, "copies": "controller_commander_cast_count" }
            }),
            json!({
                "op": "delayed_trigger",
                "controller": "$controller",
                "next_cast_copy": { "schema_version": 2, "scope": "instant_or_sorcery", "maximum_mana_value": null, "copies": 1 }
            }),
        ];

        for bad in malformed_cases {
            let map = bad.as_object().unwrap();
            assert!(
                parse_next_cast_copy(map).is_err(),
                "expected parse_next_cast_copy to reject: {bad}"
            );
            let err = lower_delayed_trigger(&ctx_v6, map, &[], &mut Vec::new()).unwrap_err();
            assert!(
                err.message.contains("deferred") && err.message.contains("invalid envelope"),
                "expected malformed deferred diagnostic for {bad}, got: {}",
                err.message
            );
        }
    }
}
