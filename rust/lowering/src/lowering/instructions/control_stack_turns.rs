//! Modal/optional choices, sequencing, conditionals, soulbond, stack counter/mana/echo,
//! turn manipulation, cast permissions, and fail-closed variant handlers.

pub(crate) mod copy;
pub(crate) mod copy_tokens_transform;
pub(crate) mod counterspell;
pub(crate) mod emblems;
pub(crate) mod emblems_emblems_choice;
pub(crate) mod extra_turn;
pub(crate) mod initiative;
pub(crate) mod monarch_misc_tail;
pub(crate) mod outcome;
pub(crate) mod outcome_life;
pub(crate) mod outcome_misc_tail;
pub(crate) mod reselect_attackers;

pub(crate) mod combat_steps;
pub(crate) mod land_plays;
pub(crate) mod monarch;
pub(crate) mod skip;
pub(crate) mod turn_control;

use serde_json::{Map, Value};
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{
    Operation, OptionalPaymentCost, RecipientRef,
};
use _np_rules_native::game::artifacts::instruction_path::{
    EffectCondition,
    InstructionBranch,
    MAX_CHILD_DEPTH,
};
use _np_rules_native::game::artifacts::recipient::OptionalControlled;
use _np_rules_native::game::artifacts::{LibraryInstruction, ObjectPredicate, TokenDefinition};
use _np_rules_native::game::state::Zone;
use super::super::context::{
    LoweringContext,
    LoweringError,
    LoweringResult,
    as_u16,
    err,
    is_spell_source,
    req_field,
    str_field,
};
use super::super::quantities::lower_public_condition;

use super::helpers::*;
use super::lower_instruction_with_derivatives;

pub(super) fn lower_choose_option_with_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match super::super::choose_option::lower_choose_option(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(_) => super::zone_moves::graveyard_return::lower_entry_return_payment(
            ctx,
            map,
            targets,
            derivatives,
        )
        .or_else(|_| {
            crate::lowering::instructions::control_stack_turns::reselect_attackers::lower_reselect_attack_batch(ctx, map, targets, derivatives)
        })
        .or_else(|_| {
            crate::lowering::instructions::control_stack_turns::reselect_attackers::lower_attacking_card_entry(ctx, map, targets, derivatives)
        })
        .or_else(|_| {
            super::super::choose_option::modes::lower_choose_option_w7(ctx, map, targets, derivatives)
        }),
    }
}

pub(super) fn lower_choose_objects_with_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match super::super::choose_option::lower_controlled_return(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(_) => {
            if map.contains_key("copy_source") {
                return crate::lowering::instructions::control_stack_turns::copy_tokens_transform::lower_choose_objects_copy_source(
                    ctx,
                    map,
                    targets,
                    derivatives,
                );
            }
            if map.contains_key("own_commander_return") {
                return crate::lowering::instructions::zone_moves::graveyard_return::lower_own_commander_return(
                    ctx,
                    map,
                    targets,
                    derivatives,
                );
            }
            if map.contains_key("owned_commander_mana_value") {
                return crate::lowering::instructions::zone_moves::graveyard_return::lower_owned_commander_mana_value(
                    ctx,
                    map,
                    targets,
                    derivatives,
                );
            }
            super::super::choose_option::modes::lower_choose_objects_w7(ctx, map, targets, derivatives)
        }
    }
}

pub(super) fn lower_offer_optional_payment_with_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match super::super::batch_ops::lower_offer_optional_payment(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(_) => crate::lowering::instructions::zone_moves::sacrifice_removal_sac::lower_offer_optional_source_sacrifice(
            ctx,
            map,
            targets,
            derivatives,
        )
        .or_else(|_| {
            super::super::choose_option::payments::lower_offer_optional_payment_w7(
                ctx,
                map,
                targets,
                derivatives,
            )
        }),
    }
}

pub(super) fn lower_offer_optional_effect(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 {
        return Err(err("offer_optional_effect requires schema version 3+"));
    }
    let has_schema_version = map.contains_key("schema_version");
    if has_schema_version {
        require_exact_keys(map, &["op", "player", "effects", "schema_version"])?;
        match as_u16(&map["schema_version"]) {
            Some(v) if v >= 1 => {}
            other => {
                return Err(err(format!(
                    "offer_optional_effect has unsupported schema_version {other:?}"
                )));
            }
        }
    } else {
        require_exact_keys(map, &["op", "player", "effects"])?;
    }
    let children = req_array(map, "effects")?;
    if children.is_empty() {
        return Err(err(
            "offer_optional_effect requires at least one child effect",
        ));
    }

    // Affected target-controller optional basic-land search (V6, e.g. Path to Exile).
    if let Some(player_obj) = map["player"].as_object() {
        if has_schema_version
            || ctx.schema_version < 6
            || !is_spell_source(ctx)
            || targets.len() != 1
            || !is_target_info_ref(player_obj, "target_controller_information")
            || !ctx.has_capability("resolution.target_controller_information")
            || children.len() != 1
        {
            return Err(err(
                "target-controller optional effect lacks exact departed controller",
            ));
        }
        let ability = require_ability(ctx)?;
        let idx = ctx
            .current_instruction_index
            .ok_or_else(|| err("target-controller optional search requires instruction index"))?;
        if idx == 0
            || !ability
                .effects
                .get(idx - 1)
                .is_some_and(is_exile_permanent_target0)
        {
            return Err(err(
                "target-controller optional search requires preceding exile_permanent on `$target.0`",
            ));
        }
        let search = children[0]
            .as_object()
            .ok_or_else(|| err("affected search child must be an object"))?;
        let sp = search
            .get("searching_player")
            .and_then(Value::as_object)
            .ok_or_else(|| err("affected search requires searching_player"))?;
        let count_ok = search
            .get("count")
            .and_then(Value::as_object)
            .is_some_and(|c| as_u16(&c["minimum"]) == Some(1) && as_u16(&c["maximum"]) == Some(1));
        let selector_ok = search
            .get("selector")
            .and_then(Value::as_object)
            .is_some_and(is_basic_land_selector);
        if str_field(search, "op") != Some("search")
            || !is_target_info_ref(sp, "target_controller_information")
            || str_field(search, "zone") != Some("library")
            || !count_ok
            || !selector_ok
            || search.get("shuffle_after").and_then(Value::as_bool) != Some(true)
            || str_field(search, "destination") != Some("battlefield")
            || search
                .get("enters_tapped_override")
                .and_then(Value::as_bool)
                != Some(true)
        {
            return Err(err("affected optional search shape is not supported"));
        }
        return Ok(Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: RecipientRef::TargetController { slot: 0 },
                body: vec![Operation::Library {
                    instruction: LibraryInstruction::SearchTargetControllerBasic { slot: 0 },
                }],
            },
        });
    }

    if str_field(map, "player") != Some("$controller") {
        return Err(err("optional instruction requires `$controller` actor"));
    }
    let body = lower_child_ops(
        ctx,
        InstructionBranch::Optional,
        children,
        targets,
        derivatives,
        1,
    )?;
    Ok(Operation::OptionalControlled {
        optional: OptionalControlled {
            actor: RecipientRef::Controller,
            body,
        },
    })
}

pub(super) fn lower_offer_draw(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version >= 6
        && is_event_zone(ctx, "creature.attacks", "battlefield")
        && targets.is_empty()
        && map.contains_key("event_optional_draw_version")
    {
        require_exact_keys(
            map,
            &[
                "op",
                "drawer",
                "player",
                "count",
                "private",
                "event_optional_draw_version",
            ],
        )?;
        if as_u16(&map["event_optional_draw_version"]) != Some(1)
            || str_field(map, "drawer") != Some("$context.defending_player")
            || str_field(map, "player") != Some("$context.defending_player")
            || as_u16(&map["count"]) != Some(1)
            || map["private"].as_bool() != Some(true)
        {
            return Err(err(
                "offer_draw on creature.attacks requires event_optional_draw_version 1 private defending player draw 1",
            ));
        }
        return Ok(Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: RecipientRef::ContextPlayer,
                body: vec![Operation::DrawFor {
                    amount: 1,
                    recipient: RecipientRef::ContextPlayer,
                }],
            },
        });
    }
    let allowed_event = is_event_zone(ctx, "creature.dies.self", "battlefield")
        || is_v6_damage_trigger(ctx);
    if ctx.schema_version < 5 || !allowed_event || !targets.is_empty() {
        return Err(err(
            "offer_draw requires an untargeted V5+ self-death trigger or V6+ battlefield damage trigger",
        ));
    }
    require_exact_keys(map, &["op", "drawer", "player", "count", "private"])?;
    if str_field(map, "drawer") != Some("$controller")
        || str_field(map, "player") != Some("$controller")
        || as_u16(&map["count"]) != Some(1)
        || map["private"].as_bool() != Some(true)
    {
        return Err(err("offer_draw requires private controller draw 1"));
    }
    Ok(Operation::OptionalControlled {
        optional: OptionalControlled {
            actor: RecipientRef::Controller,
            body: vec![Operation::Draw { amount: 1 }],
        },
    })
}

fn lower_child_ops(
    ctx: &LoweringContext<'_>,
    branch: InstructionBranch,
    items: &[Value],
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    depth: usize,
) -> LoweringResult<Vec<Operation>> {
    if depth > MAX_CHILD_DEPTH {
        return Err(err(format!(
            "nested instruction body exceeds MAX_CHILD_DEPTH ({MAX_CHILD_DEPTH})"
        )));
    }
    if items.is_empty() {
        return Err(err(
            "nested instruction body must contain at least one instruction",
        ));
    }
    let mut body = Vec::with_capacity(items.len());
    for (index, item) in items.iter().enumerate() {
        if index > 0
            && super::super::linked_exile::is_paired_source_departure_return(&items[index - 1], item)
        {
            continue;
        }
        let map = item
            .as_object()
            .ok_or_else(|| err("effect instruction must be a JSON object"))?;
        let op = map
            .get("op")
            .and_then(Value::as_str)
            .ok_or_else(|| err("effect instruction lacks a string `op` field"))?;
        let child_ctx = ctx.with_instruction_child(branch, body.len());
        let lowered = match op {
            "sequence" => {
                lower_sequence_with_depth(&child_ctx, map, targets, derivatives, depth + 1)?
            }
            _ => lower_instruction_with_derivatives(&child_ctx, item, targets, derivatives)?,
        };
        body.push(lowered);
    }
    Ok(body)
}

fn lower_sequence_with_depth(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    depth: usize,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("sequence requires schema version 4+"));
    }
    let items = if let Some(arr) = map.get("body") {
        require_exact_keys(map, &["op", "body"])?;
        arr.as_array()
            .ok_or_else(|| err("sequence `body` must be an array"))?
    } else if let Some(arr) = map.get("effects") {
        require_exact_keys(map, &["op", "effects"])?;
        arr.as_array()
            .ok_or_else(|| err("sequence `effects` must be an array"))?
    } else {
        return Err(err("sequence requires `body` or `effects` array"));
    };
    let body = lower_child_ops(
        ctx,
        InstructionBranch::Sequence,
        items,
        targets,
        derivatives,
        depth,
    )?;
    Ok(Operation::Sequence { body })
}

pub(super) fn lower_sequence(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    lower_sequence_with_depth(ctx, map, targets, derivatives, 1)
}

pub(super) fn lower_conditional(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    lower_conditional_with_groups(ctx, map, targets, &[], derivatives)
}

pub(super) fn lower_conditional_with_groups(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    target_groups: &[_np_rules_native::game::artifacts::action_targets::TargetGroup],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_conditional_base(ctx, map, targets, target_groups, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => crate::lowering::instructions::zone_moves::from_hand::lower_kicked_conditional_general(
            ctx,
            map,
            targets,
            derivatives,
        )
        .or_else(|_| {
            crate::lowering::instructions::zone_moves::sacrifice_removal_sac::lower_kicked_branch_general(ctx, map, targets, derivatives)
        })
        .map_err(|_| existing_err),
    }
}

fn lower_conditional_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    target_groups: &[_np_rules_native::game::artifacts::action_targets::TargetGroup],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err("conditional branch requires schema version 4+"));
    }
    let cond_kind = map
        .get("condition")
        .and_then(Value::as_object)
        .and_then(|c| str_field(c, "kind"));
    if cond_kind != Some("kicked_cast") && ctx.schema_version >= 6 {
        require_resolving_source(ctx, true, true)?;
        const ALLOWED_KEYS: &[&str] = &[
            "op",
            "schema_version",
            "player",
            "condition",
            "effects",
            "otherwise_effects",
            "mechanic_ids",
            "prefix_mechanic_ids",
            "otherwise_mechanic_ids",
            "resolution_ordinal",
            "target_binding",
            "source_binding",
            "cast_fact",
            "condition_target",
        ];
        for key in map.keys() {
            if !ALLOWED_KEYS.contains(&key.as_str()) {
                return Err(err(format!(
                    "apply_if_public_condition has unsupported field `{key}`"
                )));
            }
        }
        if let Some(val) = map.get("resolution_ordinal") {
            if !val.is_null() {
                return Err(err(
                    "apply_if_public_condition `resolution_ordinal` must be null",
                ));
            }
        }
        let has_condition_target = map.contains_key("condition_target");
        if let Some(target_binding) = map.get("target_binding") {
            let valid_tb_ver = if has_condition_target {
                matches!(map.get("schema_version").and_then(as_u16), Some(8 | 16 | 17))
            } else {
                map.get("schema_version").and_then(as_u16) == Some(8)
            };
            if !valid_tb_ver {
                return Err(err(
                    "apply_if_public_condition `target_binding` requires `schema_version: 8`",
                ));
            }
            let ability = require_ability(ctx)?;
            let Some(expected) = ability.target_schema.as_ref() else {
                return Err(err(
                    "apply_if_public_condition `target_binding` requires a targeted ability",
                ));
            };
            let condition_slot = crate::lowering::predicates::public_state_choice::extract_condition_target_slot(map)?
                .map(usize::from);
            let matches_schema = crate::lowering::predicates::apply_if_target::target_binding_matches_ability_schema(
                target_binding,
                expected,
                condition_slot,
            );
            if (targets.is_empty() && target_groups.is_empty()) || !matches_schema {
                return Err(err(
                    "apply_if_public_condition `target_binding` must match the ability target schema",
                ));
            }
        }
        if let Some(source_binding) = map.get("source_binding") {
            if map.get("schema_version").and_then(as_u16) != Some(9) {
                return Err(err(
                    "apply_if_public_condition `source_binding` requires `schema_version: 9`",
                ));
            }
            if source_binding.as_str() != Some("$source") {
                return Err(err(
                    "apply_if_public_condition `source_binding` must be `\"$source\"`",
                ));
            }
        }
        if str_field(map, "player") != Some("$controller") {
            return Err(err(
                "apply_if_public_condition requires `player: \"$controller\"`",
            ));
        }
        let effect_condition = if has_condition_target {
            use crate::lowering::predicates::public_state_choice::{
                ConditionTargetClassification, classify_condition_target_envelope,
            };
            match classify_condition_target_envelope(map, targets)? {
                ConditionTargetClassification::ControllerCondition(inner) => {
                    EffectCondition::PublicCondition(lower_public_condition(
                        inner,
                        ctx.schema_version,
                    )?)
                }
                ConditionTargetClassification::TargetCondition { slot, inner } => {
                    EffectCondition::PublicCondition(
                        crate::lowering::predicates::apply_if_target::lower_target_scope_condition(
                            inner,
                            slot,
                            ctx.schema_version,
                        )?,
                    )
                }
                ConditionTargetClassification::NightScope => EffectCondition::PublicCondition(
                    crate::lowering::predicates::apply_if_target::lower_night_scope_condition(),
                ),
                ConditionTargetClassification::TargetPredicateRequired { kind, scope } => {
                    let missing = if scope == "night" {
                        "PublicCondition::IsNight"
                    } else {
                        "PublicCondition::TargetMatches"
                    };
                    return fail_missing_variant(
                        format!(
                            "apply_if_public_condition ({kind}, scope={scope}, condition_target)"
                        ),
                        missing,
                    );
                }
            }
        } else if map.contains_key("cast_fact") {
            match crate::lowering::instructions::control_stack_turns::outcome::validate_cast_fact_envelope(ctx, map)? {
                Some(condition) => EffectCondition::PublicCondition(condition),
                None => EffectCondition::PaidKicker,
            }
        } else {
            let cond_val = req_field(map, "condition")?;
            EffectCondition::PublicCondition(lower_public_condition(cond_val, ctx.schema_version)?)
        };
        let then_items = req_array(map, "effects")?;
        let then_body = if then_items.is_empty() {
            Vec::new()
        } else {
            lower_child_ops(
                ctx,
                InstructionBranch::Then,
                then_items,
                targets,
                derivatives,
                1,
            )?
        };
        let else_body = match map.get("otherwise_effects") {
            None => Vec::new(),
            Some(val) => {
                let items = val.as_array().ok_or_else(|| {
                    err("apply_if_public_condition `otherwise_effects` must be an array")
                })?;
                if items.is_empty() {
                    Vec::new()
                } else {
                    lower_child_ops(ctx, InstructionBranch::Else, items, targets, derivatives, 1)?
                }
            }
        };
        if (then_body.is_empty() && else_body.is_empty())
            || then_body
                .iter()
                .chain(else_body.iter())
                .any(|child| matches!(child, Operation::Conditional { .. }))
        {
            return Err(err(
                "public condition requires at least one non-empty branch and no nested conditional",
            ));
        }
        return Ok(Operation::Conditional {
            condition: effect_condition,
            then_body,
            else_body,
        });
    }
    if cond_kind == Some("kicked_cast")
        && ctx.schema_version >= 6
        && matches!(as_u16(&map["schema_version"]), Some(4 | 5))
    {
        if !is_spell_source(ctx) {
            return Err(err("conditional branch requires a V4+ resolving spell"));
        }
        const KICKED_V6_KEYS: &[&str] = &[
            "op",
            "schema_version",
            "player",
            "cast_fact",
            "condition",
            "effects",
            "otherwise_effects",
            "mechanic_ids",
            "prefix_mechanic_ids",
            "otherwise_mechanic_ids",
        ];
        for key in map.keys() {
            if !KICKED_V6_KEYS.contains(&key.as_str()) {
                return Err(err(format!(
                    "apply_if_public_condition has unsupported field `{key}`"
                )));
            }
        }
        if str_field(map, "player") != Some("$controller")
            || str_field(map, "cast_fact") != Some("$context.kicked")
        {
            return Err(err("conditional branch has invalid kicked-cast envelope"));
        }
        let cond = map["condition"]
            .as_object()
            .ok_or_else(|| err("conditional `condition` must be an object"))?;
        if str_field(cond, "kind") != Some("kicked_cast")
            || as_u16(&cond["schema_version"]) != Some(1)
        {
            return Err(err("only kicked_cast condition v1 is supported"));
        }
        let ability = require_ability(ctx)?;
        let has_kicker =
            super::super::costs::lower_spell_cost(ctx, ability)?.is_some_and(|cost| cost.kicker.is_some());
        if !has_kicker {
            return Err(err(
                "conditional branch references an undeclared kicker payment",
            ));
        }
        let then_items = req_array(map, "effects")?;
        let then_body = if then_items.is_empty() {
            Vec::new()
        } else {
            lower_child_ops(
                ctx,
                InstructionBranch::Then,
                then_items,
                targets,
                derivatives,
                1,
            )?
        };
        let else_body = match map.get("otherwise_effects") {
            None => Vec::new(),
            Some(val) => {
                let items = val.as_array().ok_or_else(|| {
                    err("apply_if_public_condition `otherwise_effects` must be an array")
                })?;
                if items.is_empty() {
                    Vec::new()
                } else {
                    lower_child_ops(ctx, InstructionBranch::Else, items, targets, derivatives, 1)?
                }
            }
        };
        if then_body.is_empty()
            || then_body
                .iter()
                .chain(else_body.iter())
                .any(|child| matches!(child, Operation::Conditional { .. }))
        {
            return Err(err(
                "kicked conditional branch requires a non-empty then branch and no nested conditional",
            ));
        }
        return Ok(Operation::Conditional {
            condition: EffectCondition::PaidKicker,
            then_body,
            else_body,
        });
    }
    if !is_spell_source(ctx) {
        return Err(err("conditional branch requires a V4+ resolving spell"));
    }
    if let Some(kind) = cond_kind {
        if kind != "kicked_cast" {
            return fail_missing_variant(
                format!("apply_if_public_condition ({kind})"),
                "EffectCondition variant beyond PaidKicker / PriorZoneCardType",
            );
        }
    }
    if targets.len() != 1 {
        return Err(err("kicked conditional branch requires one spell target"));
    }
    require_exact_keys(
        map,
        &[
            "op",
            "schema_version",
            "player",
            "cast_fact",
            "condition",
            "effects",
            "mechanic_ids",
            "prefix_mechanic_ids",
        ],
    )?;
    if as_u16(&map["schema_version"]) != Some(2)
        || str_field(map, "player") != Some("$controller")
        || str_field(map, "cast_fact") != Some("$context.kicked")
    {
        return Err(err("conditional branch has invalid kicked-cast envelope"));
    }
    let cond = map["condition"]
        .as_object()
        .ok_or_else(|| err("conditional `condition` must be an object"))?;
    if str_field(cond, "kind") != Some("kicked_cast") || as_u16(&cond["schema_version"]) != Some(1)
    {
        return Err(err("only kicked_cast condition v1 is supported"));
    }
    let idx = ctx
        .current_instruction_index
        .ok_or_else(|| err("conditional branch requires an instruction index"))?;
    let ability = require_ability(ctx)?;
    let has_kicker =
        super::super::costs::lower_spell_cost(ctx, ability)?.is_some_and(|cost| cost.kicker.is_some());
    if !has_kicker {
        return Err(err(
            "conditional branch references an undeclared kicker payment",
        ));
    }
    if idx == 0 || idx >= ability.effects.len() {
        return Err(err(
            "kicked branch requires a preceding return-to-hand instruction",
        ));
    }
    let prev = ability.effects[idx - 1]
        .as_object()
        .ok_or_else(|| err("preceding instruction must be an object"))?;
    if str_field(prev, "op") != Some("bounce") || str_field(prev, "card") != Some("$target.0") {
        return Err(err("kicked branch must follow bounce on `$target.0`"));
    }
    let children = req_array(map, "effects")?;
    if children.len() != 1 {
        return Err(err("kicked branch requires exactly one child instruction"));
    }
    let child_ctx = ctx.with_instruction_child(InstructionBranch::Then, 0);
    let child = lower_instruction_with_derivatives(&child_ctx, &children[0], &[], derivatives)?;
    Ok(Operation::Conditional {
        condition: EffectCondition::PaidKicker,
        then_body: vec![child],
        else_body: Vec::new(),
    })
}

pub(super) fn lower_soulbond_choice(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 || !targets.is_empty() || !ctx.has_capability("pairing.soulbond") {
        return Err(err(
            "soulbond choice lacks V6, untargeted scope, or pairing.soulbond",
        ));
    }
    let ab = require_ability(ctx)?;
    if ab.active_zone != "battlefield"
        || !matches!(
            ab.event.as_str(),
            "permanent.enter.self" | "permanent.enter"
        )
    {
        return Err(err("soulbond choice requires a battlefield entry trigger"));
    }
    let other = ab.event == "permanent.enter";
    let expected_mode = if other { "other_entry" } else { "source_entry" };
    require_exact_keys(
        map,
        &[
            "op",
            "player",
            "source_ref",
            "source_identity",
            "mode",
            "entered_ref",
            "entered_identity",
        ],
    )?;
    if str_field(map, "player") != Some("$controller")
        || str_field(map, "source_ref") != Some("$source")
        || str_field(map, "source_identity") != Some("$context.source_logical_object_id")
        || str_field(map, "mode") != Some(expected_mode)
    {
        return Err(err("soulbond choice fields do not match its entry trigger"));
    }
    if other {
        if str_field(map, "entered_ref") != Some("$context.card")
            || str_field(map, "entered_identity") != Some("$context.card_object_identity")
        {
            return Err(err("soulbond other_entry lacks context card bindings"));
        }
    } else if !map["entered_ref"].is_null() || !map["entered_identity"].is_null() {
        return Err(err("soulbond source_entry requires null entered bindings"));
    }
    Ok(Operation::SoulbondChoice)
}

pub(super) fn lower_counter_stack_target(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_counter_stack_target_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            let Some(ab) = ctx.current_ability else {
                return Err(existing_err);
            };
            let ability_kind = match ab.event.as_str() {
                "resolve" => "spell",
                "activate" => "activated",
                _ => "triggered",
            };
            crate::lowering::instructions::control_stack_turns::counterspell::lower_counter_stack_target_native_ext(
                u32::from(ctx.schema_version),
                map,
                ability_kind,
                &ab.active_zone,
                &ab.event,
                targets,
            )
        }
    }
}

fn lower_counter_stack_target_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let destination = if let Some(raw_dest) = map.get("counter_destination") {
        if ctx.schema_version < 6 {
            return Err(err("counter_destination requires schema version 6+"));
        }
        require_exact_keys(map, &["op", "stack", "counter_destination"])?;
        match raw_dest.as_str() {
            Some("graveyard") => {
                _np_rules_native::game::artifacts::instruction::CounterTargetDestination::Graveyard
            }
            Some("exile") => _np_rules_native::game::artifacts::instruction::CounterTargetDestination::Exile,
            Some("owner_hand") => {
                _np_rules_native::game::artifacts::instruction::CounterTargetDestination::OwnerHand
            }
            Some("library_top") => {
                _np_rules_native::game::artifacts::instruction::CounterTargetDestination::OwnerLibraryTop
            }
            Some("library_bottom") => {
                _np_rules_native::game::artifacts::instruction::CounterTargetDestination::OwnerLibraryBottom
            }
            other => {
                return Err(err(format!(
                    "unsupported counter_destination `{}`",
                    other.unwrap_or("<non-string>")
                )));
            }
        }
    } else {
        require_exact_keys(map, &["op", "stack"])?;
        _np_rules_native::game::artifacts::instruction::CounterTargetDestination::Graveyard
    };
    if !is_spell_source(ctx)
        || str_field(map, "stack") != Some("$target.0")
        || !matches!(
            targets,
            [TargetRequirement::StackSpell {
                exclude_self: true,
                ..
            }]
        )
    {
        return Err(err(
            "counter_stack_target requires a resolving spell and non-self stack target",
        ));
    }
    Ok(Operation::CounterStackTarget {
        target: 0,
        destination,
    })
}

pub(super) fn lower_counter_unless_pay(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "counter_unless_pay requires a V6 resolving spell or ability targeting a spell",
        ));
    }
    let spell_source = is_spell_source(ctx);
    if !spell_source {
        require_resolving_source(ctx, true, true)?;
    }
    let first_target_ok = match targets.first() {
        Some(TargetRequirement::StackSpell { exclude_self, .. }) => {
            !spell_source || *exclude_self
        }
        _ => false,
    };
    let is_group_clause_0 = str_field(map, "stack")
        == Some(counterspell::TARGET_GROUP_CLAUSE_0_BINDING)
        && str_field(map, "player")
            == Some(counterspell::TARGET_GROUP_CLAUSE_0_CONTROLLER_BINDING);
    let target_ok = if is_group_clause_0 {
        !targets.is_empty() && first_target_ok
    } else {
        targets.len() == 1 && first_target_ok
    };
    if !target_ok {
        return Err(err(
            "counter_unless_pay requires a V6 resolving spell or ability targeting a spell",
        ));
    }
    if map
        .get("cost")
        .and_then(|c| c.get("GENERIC"))
        .is_some_and(Value::is_object)
    {
        return counterspell::lower_counter_unless_pay_dynamic_cost(ctx.schema_version, map);
    }
    require_exact_keys(map, &["op", "cost", "player", "schema_version", "stack"])?;
    let binding_ok = (str_field(map, "stack") == Some(counterspell::TARGET_ZERO_BINDING)
        && str_field(map, "player") == Some(counterspell::TARGET_ZERO_CONTROLLER_BINDING))
        || is_group_clause_0;
    if as_u16(&map["schema_version"]) != Some(2) || !binding_ok {
        return Err(err(
            "counter_unless_pay must quote targeted spell's controller",
        ));
    }
    let cost_map = map["cost"]
        .as_object()
        .ok_or_else(|| err("counter_unless_pay cost must be an object"))?;
    let price = parse_mana_cost_map(cost_map)?;
    if price.generic == 0 || price.colored != [0; 6] {
        return Err(err(
            "counter_unless_pay requires a positive generic mana price",
        ));
    }
    Ok(Operation::CounterUnlessPaid { target: 0, price })
}

pub(super) fn lower_echo(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5
        || !is_event_zone(ctx, "step.begin", "battlefield")
        || !targets.is_empty()
        || !ctx.has_capability("trigger.keyword.echo.fixed_mana")
    {
        return Err(err(
            "echo_upkeep requires an untargeted controller upkeep trigger",
        ));
    }
    require_exact_keys(map, &["op", "source", "player", "cost"])?;
    if str_field(map, "source") != Some("$source")
        || str_field(map, "player") != Some("$controller")
    {
        return Err(err("echo_upkeep requires `$source` and `$controller`"));
    }
    let cost_map = map["cost"]
        .as_object()
        .ok_or_else(|| err("echo cost must be an object"))?;
    let price = parse_mana_cost_map(cost_map)?;
    if price.generic == 0 && price.colored == [0; 6] {
        return Err(err("echo price must be non-zero"));
    }
    Ok(Operation::Echo { price })
}

pub(super) fn lower_extra_turn(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_extra_turn_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            crate::lowering::instructions::control_stack_turns::extra_turn::lower_extra_turn_tail(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_extra_turn_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5
        || !is_spell_source(ctx)
        || targets != [TargetRequirement::Player]
        || ctx.current_instruction_index != Some(0)
        || !ctx.has_capability("turn.extra.fixed_after_current")
    {
        return Err(err(
            "extra_turn requires sole announced player target on resolving spell",
        ));
    }
    require_exact_keys(map, &["op", "player", "source"])?;
    if str_field(map, "player") != Some("$target.0") || str_field(map, "source") != Some("$source")
    {
        return Err(err("extra_turn requires `$target.0` and `$source`"));
    }
    Ok(Operation::ExtraTurn {
        recipient: RecipientRef::AnnouncedTarget { slot: 0 },
    })
}

pub(super) fn lower_skip_next_turn(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_skip_next_turn_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            skip::lower_schedule_turn_skip(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_skip_next_turn_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5
        || !is_spell_source(ctx)
        || !targets.is_empty()
        || ctx.current_instruction_index != Some(1)
        || !ctx.has_capability("turn.boundary.scheduled_skip")
    {
        return Err(err(
            "schedule_turn_skip lacks its exact ordered controller body",
        ));
    }
    require_exact_keys(map, &["op", "player", "spec"])?;
    let spec = map["spec"]
        .as_object()
        .ok_or_else(|| err("schedule_turn_skip spec must be an object"))?;
    require_exact_keys(spec, &["boundary", "count", "scope"])?;
    if str_field(map, "player") != Some("$controller")
        || str_field(spec, "boundary") != Some("turn")
        || as_u16(&spec["count"]) != Some(1)
        || str_field(spec, "scope") != Some("next")
    {
        return Err(err(
            "schedule_turn_skip requires exact controller next-turn count 1",
        ));
    }
    Ok(Operation::SkipNextTurn {
        recipient: RecipientRef::Controller,
    })
}

pub(super) fn lower_grant_cast_permission(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_grant_cast_permission_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => land_plays::lower_additional_land_play(
            ctx,
            map,
            targets,
            derivatives,
        )
        .or_else(|_| {
            crate::lowering::cast_permissions::next_spell::lower_grant_cast_permission_extended(
                ctx,
                map,
                targets,
                derivatives,
            )
        })
        .map_err(|_| existing_err),
    }
}

fn lower_grant_cast_permission_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version >= 6 && map.contains_key("additional_land_plays") {
        require_exact_keys(
            map,
            &["op", "additional_land_plays", "player", "schema_version"],
        )?;
        if !is_spell_source(ctx)
            || !targets.is_empty()
            || as_u16(&map["additional_land_plays"]) != Some(1)
            || str_field(map, "player") != Some("$controller")
            || as_u16(&map["schema_version"]) != Some(1)
            || !ctx.has_capability("land.play.additional.turn_duration")
        {
            return Err(err(
                "additional_land_play lacks exact controller and turn-duration authority",
            ));
        }
        return Ok(Operation::AdditionalLandPlay);
    }
    Err(err("unsupported grant_cast_permission instruction shape"))
}

pub(super) fn lower_add_one_mana(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 || !targets.is_empty() {
        return Err(err(
            "add_one_mana requires schema version 6+ and no targets",
        ));
    }
    require_exact_keys(map, &["op"])?;
    Ok(Operation::AddOneMana)
}

pub(super) fn fail_missing_variant(
    opcode: impl std::fmt::Display,
    variant: &str,
) -> LoweringResult<Operation> {
    Err(err(format!(
        "`{opcode}` requires missing native artifact variant `{variant}`"
    )))
}

pub(super) fn lower_madness_cast_choice(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 || !targets.is_empty() {
        return Err(err("madness_cast_choice requires V6 and no targets"));
    }
    const ALLOWED_KEYS: &[&str] = &["op", "cost", "mana", "madness", "player", "schema_version"];
    for key in map.keys() {
        if !ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "madness_cast_choice has unsupported field `{key}`"
            )));
        }
    }
    if let Some(player) = map.get("player") {
        if player.as_str() != Some("$controller") {
            return Err(err("madness_cast_choice requires `$controller` player"));
        }
    }
    if let Some(ver) = map.get("schema_version") {
        if as_u16(ver) != Some(1) {
            return Err(err("madness_cast_choice requires schema_version 1"));
        }
    }
    let cost_map = match (map.get("cost"), map.get("mana"), map.get("madness")) {
        (Some(c), None, None) | (None, Some(c), None) => c
            .as_object()
            .ok_or_else(|| err("madness_cast_choice mana cost must be an object"))?,
        (None, None, Some(m)) => {
            let madness = m
                .as_object()
                .ok_or_else(|| err("madness_cast_choice `madness` descriptor must be an object"))?;
            if str_field(madness, "kind") != Some("madness") {
                return Err(err(
                    "madness_cast_choice requires `madness.kind == \"madness\"`",
                ));
            }
            if let Some(sv) = madness.get("schema_version") {
                if as_u16(sv) != Some(1) {
                    return Err(err("only ordinary fixed-mana Madness v1 is supported"));
                }
            }
            if let Some(extra) = madness.get("additional_costs") {
                let empty = extra.is_null() || extra.as_array().is_some_and(Vec::is_empty);
                if !empty {
                    return Err(err(
                        "only ordinary fixed-mana Madness without additional_costs is supported",
                    ));
                }
            }
            madness
                .get("mana_cost")
                .and_then(Value::as_object)
                .ok_or_else(|| err("madness_cast_choice requires non-null `madness.mana_cost`"))?
        }
        _ => {
            return Err(err(
                "madness_cast_choice requires exactly one of `cost`, `mana`, or `madness`",
            ));
        }
    };
    let mana = parse_mana_cost_map(cost_map)?;
    Ok(Operation::MadnessCastChoice { mana })
}

pub(super) fn lower_optional_mana_payment(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if let Some(res) =
        crate::lowering::instructions::zone_moves::sacrifice_mana::try_lower_unconditional_source_sacrifice(ctx, map, targets)
    {
        return res;
    }
    match lower_optional_mana_payment_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(base_err) => {
            let is_non_mana_payment = map
                .get("payment")
                .and_then(Value::as_object)
                .and_then(|p| str_field(p, "kind"))
                .is_some_and(|k| k != "mana");
            let has_source = map.contains_key("source");
            if !is_non_mana_payment && !has_source {
                return Err(base_err);
            }
            crate::lowering::instructions::zone_moves::sacrifice_removal_sac::lower_offer_optional_source_sacrifice(
                ctx,
                map,
                targets,
                derivatives,
            )
            .or_else(|_| {
                super::super::choose_option::payments::lower_offer_optional_payment_w7(
                    ctx,
                    map,
                    targets,
                    derivatives,
                )
            })
        }
    }
}

fn lower_optional_mana_payment_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "offer_optional_mana_payment requires schema version 6+",
        ));
    }
    if map.contains_key("action") {
        return lower_commander_learn(map);
    }
    let payment_price = if let Some(payment_val) = map.get("payment") {
        let payment = payment_val
            .as_object()
            .ok_or_else(|| err("offer_optional_mana_payment `payment` must be an object"))?;
        if str_field(payment, "kind") != Some("mana") {
            return super::super::batch_ops::lower_offer_optional_payment(ctx, map, targets, derivatives);
        }
        let reqs = payment
            .get("requirements")
            .and_then(Value::as_object)
            .ok_or_else(|| {
                err("offer_optional_mana_payment mana `payment.requirements` must be an object")
            })?;
        Some(parse_mana_cost_map(reqs)?)
    } else {
        None
    };
    if map.contains_key("source") {
        return match crate::lowering::instructions::zone_moves::sacrifice_sacrifice_opt::lower_source_sacrifice_optional_payment(
            ctx.schema_version,
            map,
            targets,
        )? {
            crate::lowering::instructions::zone_moves::sacrifice_sacrifice_opt::SourceSacrificeOutcome::Lowered(op) => Ok(op),
            crate::lowering::instructions::zone_moves::sacrifice_sacrifice_opt::SourceSacrificeOutcome::NeedsRuntimeVariant(spec) => {
                Err(LoweringError::native(spec.missing_variant_diagnostic()))
            }
        };
    }
    const ALLOWED_KEYS: &[&str] = &[
        "op",
        "player",
        "cost",
        "payment",
        "effects",
        "then_body",
        "else_body",
        "else_effects",
        "declined_effects",
        "reflexive_program",
        "schema_version",
        "kind",
        "reason",
        "role",
    ];
    for key in map.keys() {
        if !ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "offer_optional_mana_payment has unsupported field `{key}`"
            )));
        }
    }
    if let Some(ver) = map.get("schema_version") {
        if !matches!(as_u16(ver), Some(1 | 2 | 4 | 14)) {
            return Err(err(
                "offer_optional_mana_payment has unsupported schema_version",
            ));
        }
    }
    let payer = match str_field(map, "player") {
        Some("$controller") => RecipientRef::Controller,
        Some("$target.current_controller.0") => {
            if targets.len() != 1 {
                return Err(err(
                    "offer_optional_mana_payment target controller requires one target",
                ));
            }
            RecipientRef::TargetController { slot: 0 }
        }
        Some("$target.0") => {
            if targets.len() != 1 {
                return Err(err(
                    "offer_optional_mana_payment target payer requires one target",
                ));
            }
            RecipientRef::AnnouncedTarget { slot: 0 }
        }
        other => {
            return Err(err(format!(
                "offer_optional_mana_payment has unsupported player {other:?}"
            )));
        }
    };
    let price = match (map.get("cost"), payment_price) {
        (Some(cost_val), None) => {
            let cost_map = cost_val
                .as_object()
                .ok_or_else(|| err("offer_optional_mana_payment `cost` must be an object"))?;
            parse_mana_cost_map(cost_map)?
        }
        (None, Some(pay_price)) => pay_price,
        (Some(cost_val), Some(pay_price)) => {
            let cost_map = cost_val
                .as_object()
                .ok_or_else(|| err("offer_optional_mana_payment `cost` must be an object"))?;
            let cost_price = parse_mana_cost_map(cost_map)?;
            if cost_price != pay_price {
                return Err(err(
                    "offer_optional_mana_payment `cost` does not match `payment.requirements`",
                ));
            }
            cost_price
        }
        (None, None) => {
            return Err(err(
                "offer_optional_mana_payment requires `cost` or mana `payment.requirements`",
            ));
        }
    };
    if price.generic == 0 && price.colored == [0; 6] {
        return Err(err("offer_optional_mana_payment cost must be non-zero"));
    }
    let reflexive_op = if let Some(reflexive_val) = map.get("reflexive_program") {
        let reflexive_map = reflexive_val.as_object().ok_or_else(|| {
            err("offer_optional_mana_payment `reflexive_program` must be an object")
        })?;
        Some(super::super::triggers::reflexive::parse_reflexive_program_v4(
            ctx,
            reflexive_map,
            targets,
            derivatives,
        )?)
    } else {
        None
    };
    let mut then_body = match (map.get("effects"), map.get("then_body")) {
        (Some(a), None) | (None, Some(a)) => {
            let then_items = a
                .as_array()
                .ok_or_else(|| err("offer_optional_mana_payment body must be an array"))?;
            if then_items.is_empty() {
                Vec::new()
            } else {
                lower_child_ops(
                    ctx,
                    InstructionBranch::Then,
                    then_items,
                    targets,
                    derivatives,
                    1,
                )?
            }
        }
        (None, None) if reflexive_op.is_some() => Vec::with_capacity(1),
        _ => {
            return Err(err(
                "offer_optional_mana_payment requires exactly one of `effects` or `then_body`",
            ));
        }
    };
    if let Some(op) = reflexive_op {
        then_body.push(op);
    }
    let else_body = match (
        map.get("else_body"),
        map.get("else_effects"),
        map.get("declined_effects"),
    ) {
        (None, None, None) => Vec::new(),
        (Some(a), None, None) | (None, Some(a), None) | (None, None, Some(a)) => {
            let items = a
                .as_array()
                .ok_or_else(|| err("offer_optional_mana_payment else body must be an array"))?;
            if items.is_empty() {
                Vec::new()
            } else {
                lower_child_ops(ctx, InstructionBranch::Else, items, targets, derivatives, 1)?
            }
        }
        _ => {
            return Err(err(
                "offer_optional_mana_payment accepts at most one of `else_body`, `else_effects`, or `declined_effects`",
            ));
        }
    };
    if then_body.is_empty() && else_body.is_empty() {
        return Err(err(
            "offer_optional_mana_payment requires a non-empty then or else body",
        ));
    }
    Ok(Operation::OfferOptionalManaPayment {
        payer,
        price,
        then_body,
        else_body,
    })
}

fn lower_commander_learn(map: &Map<String, Value>) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "action", "player", "rules_scope", "schema_version"])?;
    if str_field(map, "action") != Some("learn") {
        return Err(err(
            "offer_optional_mana_payment only supports `action == \"learn\"`",
        ));
    }
    if str_field(map, "player") != Some("$controller") {
        return Err(err(
            "commander learn action requires `$controller` player",
        ));
    }
    if str_field(map, "rules_scope") != Some("commander") {
        return Err(err(
            "learn action requires `rules_scope == \"commander\"`",
        ));
    }
    if as_u16(&map["schema_version"]) != Some(5) {
        return Err(err("commander learn action requires schema_version 5"));
    }
    Ok(Operation::OfferOptionalPayment {
        payer: RecipientRef::Controller,
        cost: OptionalPaymentCost::Discard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Hand],
                ..ObjectPredicate::default()
            },
            amount: 1,
        },
        then_body: vec![Operation::Draw { amount: 1 }],
        else_body: Vec::new(),
        mandatory: false,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use _np_rules_native::game::artifacts::quantity::{
        EffectiveStat, NumericComparison, PublicCondition,
    };
    use serde_json::json;

    fn make_spell_ctx_data(effects: Vec<Value>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "card-1:resolve:front:n1".to_string(),
            ability_id: "card-1:resolve:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![],
            coverage: vec!["generated_oracle_ir".to_string()],
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Spell".to_string(),
            layout: "normal".to_string(),
            type_line: "Sorcery".to_string(),
            mana_cost: Some("{1}{G}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-1".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line: record.type_line.clone(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    fn creature_numeric_exists_op(
        characteristic: &str,
        comparison: &str,
        value: i32,
        exclude_ref: Value,
    ) -> Value {
        json!({
            "op": "apply_if_public_condition",
            "schema_version": 6,
            "player": "$controller",
            "condition": {
                "kind": "controller_creature_numeric_exists",
                "schema_version": 5,
                "amount": null,
                "counter_name": null,
                "quantity": null,
                "predicate": {
                    "colorless": null,
                    "colors_all": [],
                    "colors_any": [],
                    "commander": null,
                    "controller": null,
                    "exclude_ref": exclude_ref,
                    "excluded_controllers": [],
                    "excluded_subtypes": [],
                    "excluded_types": [],
                    "include_phased_out": false,
                    "keywords_all": [],
                    "keywords_none": [],
                    "known_to_actor": null,
                    "minimum_color_count": null,
                    "numeric_characteristic": {
                        "characteristic": characteristic,
                        "comparison": comparison,
                        "value": value
                    },
                    "owner": null,
                    "state_predicate": null,
                    "subtypes_all": [],
                    "subtypes_any": [],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": null,
                    "types_all": ["creature"],
                    "types_any": [],
                    "zones": ["battlefield"]
                }
            },
            "effects": [
                { "op": "draw", "player": "$controller", "count": 2, "private": true }
            ],
            "otherwise_effects": [
                { "op": "draw", "player": "$controller", "count": 1, "private": true }
            ],
            "mechanic_ids": [],
            "prefix_mechanic_ids": [],
            "otherwise_mechanic_ids": []
        })
    }

    #[test]
    fn lower_conditional_lowers_controller_creature_numeric_exists_power_at_least() {
        let op = creature_numeric_exists_op("power", "at_least", 4, Value::Null);
        let (rec, prog) = make_spell_ctx_data(vec![op.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let map = op.as_object().unwrap();
        let mut derivatives = Vec::new();
        let lowered = lower_conditional(&ctx, map, &[], &mut derivatives)
            .expect("controller_creature_numeric_exists should lower on v6+");
        assert!(derivatives.is_empty());
        assert_eq!(
            lowered,
            Operation::Conditional {
                condition: EffectCondition::PublicCondition(
                    PublicCondition::ControllerCreatureNumericExists {
                        characteristic: EffectiveStat::Power,
                        comparison: NumericComparison::AtLeast,
                        value: 4,
                        exclude_source: false,
                    }
                ),
                then_body: vec![Operation::Draw { amount: 2 }],
                else_body: vec![Operation::Draw { amount: 1 }],
            }
        );
    }

    #[test]
    fn lower_conditional_lowers_controller_creature_numeric_exists_toughness_at_most_excluding_source() {
        let op = creature_numeric_exists_op(
            "toughness",
            "at_most",
            2,
            json!("$source.zone_object"),
        );
        let (rec, prog) = make_spell_ctx_data(vec![op.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let map = op.as_object().unwrap();
        let mut derivatives = Vec::new();
        let lowered = lower_conditional(&ctx, map, &[], &mut derivatives)
            .expect("controller_creature_numeric_exists with exclude_ref should lower on v6+");
        assert!(derivatives.is_empty());
        match lowered {
            Operation::Conditional {
                condition:
                    EffectCondition::PublicCondition(
                        PublicCondition::ControllerCreatureNumericExists {
                            characteristic,
                            comparison,
                            value,
                            exclude_source,
                        },
                    ),
                ..
            } => {
                assert_eq!(characteristic, EffectiveStat::Toughness);
                assert_eq!(comparison, NumericComparison::AtMost);
                assert_eq!(value, 2);
                assert!(exclude_source);
            }
            other => panic!("unexpected lowered op: {other:?}"),
        }
    }

    #[test]
    fn lower_conditional_rejects_controller_creature_numeric_exists_before_v6() {
        let op = creature_numeric_exists_op("power", "at_least", 4, Value::Null);
        let (rec, prog) = make_spell_ctx_data(vec![op.clone()]);
        let base = LoweringContext::new(&rec, &prog, 5);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let map = op.as_object().unwrap();
        let mut derivatives = Vec::new();
        assert!(lower_conditional(&ctx, map, &[], &mut derivatives).is_err());
    }

    fn commander_learn_op() -> Value {
        json!({
            "action": "learn",
            "op": "offer_optional_mana_payment",
            "player": "$controller",
            "rules_scope": "commander",
            "schema_version": 5
        })
    }

    #[test]
    fn lower_optional_mana_payment_lowers_commander_learn_to_optional_discard_draw() {
        let op = commander_learn_op();
        let (rec, prog) = make_spell_ctx_data(vec![op.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let map = op.as_object().unwrap();
        let mut derivatives = Vec::new();
        let lowered = lower_optional_mana_payment(&ctx, map, &[], &mut derivatives)
            .expect("commander learn should lower on v6+");
        assert!(derivatives.is_empty());
        assert_eq!(
            lowered,
            Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: OptionalPaymentCost::Discard {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Hand],
                        ..ObjectPredicate::default()
                    },
                    amount: 1,
                },
                then_body: vec![Operation::Draw { amount: 1 }],
                else_body: Vec::new(),
                mandatory: false,
            }
        );
    }

    #[test]
    fn lower_optional_mana_payment_allows_decline_and_no_lesson_branch_for_commander_learn() {
        let op = commander_learn_op();
        let (rec, prog) = make_spell_ctx_data(vec![op.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let map = op.as_object().unwrap();
        let mut derivatives = Vec::new();
        let lowered = lower_optional_mana_payment(&ctx, map, &[], &mut derivatives)
            .expect("commander learn should lower");
        match lowered {
            Operation::OfferOptionalPayment {
                payer,
                cost,
                then_body,
                else_body,
                mandatory,
            } => {
                // Decline is always legal (mandatory: false) with no outside-game Lesson fetch
                // and no free draw without paying the discard cost.
                assert_eq!(payer, RecipientRef::Controller);
                assert!(!mandatory);
                assert!(matches!(
                    cost,
                    OptionalPaymentCost::Discard {
                        amount: 1,
                        predicate,
                    } if predicate.zones == vec![Zone::Hand]
                ));
                assert_eq!(then_body, vec![Operation::Draw { amount: 1 }]);
                assert!(else_body.is_empty());
            }
            other => panic!("expected OfferOptionalPayment for commander learn, got {other:?}"),
        }
    }

    #[test]
    fn lower_optional_mana_payment_rejects_malformed_and_pre_v6_commander_learn() {
        let base_op = commander_learn_op();
        let (rec, prog) = make_spell_ctx_data(vec![base_op.clone()]);

        // Pre-v6 schema gate.
        let pre_v6_base = LoweringContext::new(&rec, &prog, 5);
        let pre_v6_ctx = pre_v6_base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivatives = Vec::new();
        assert!(
            lower_optional_mana_payment(&pre_v6_ctx, base_op.as_object().unwrap(), &[], &mut derivatives)
                .is_err()
        );

        let v6_base = LoweringContext::new(&rec, &prog, 6);
        let v6_ctx = v6_base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);

        let mut wrong_scope = base_op.clone();
        wrong_scope["rules_scope"] = json!("constructed");
        assert!(
            lower_optional_mana_payment(&v6_ctx, wrong_scope.as_object().unwrap(), &[], &mut derivatives)
                .is_err()
        );

        let mut wrong_action = base_op.clone();
        wrong_action["action"] = json!("venture");
        assert!(
            lower_optional_mana_payment(&v6_ctx, wrong_action.as_object().unwrap(), &[], &mut derivatives)
                .is_err()
        );

        let mut wrong_player = base_op.clone();
        wrong_player["player"] = json!("$target.0");
        assert!(
            lower_optional_mana_payment(&v6_ctx, wrong_player.as_object().unwrap(), &[], &mut derivatives)
                .is_err()
        );

        let mut wrong_ver = base_op.clone();
        wrong_ver["schema_version"] = json!(6);
        assert!(
            lower_optional_mana_payment(&v6_ctx, wrong_ver.as_object().unwrap(), &[], &mut derivatives)
                .is_err()
        );

        let mut extra_field = base_op;
        extra_field["lesson_zone"] = json!("outside_game");
        assert!(
            lower_optional_mana_payment(&v6_ctx, extra_field.as_object().unwrap(), &[], &mut derivatives)
                .is_err()
        );
    }

    #[test]
    fn lower_offer_optional_payment_with_w7_lowers_untargeted_reflexive_and_surfaces_target_schema_error() {
        let untargeted = json!({
            "op": "offer_optional_payment",
            "player": "$controller",
            "schema_version": 4,
            "payment": {
                "amount": 1,
                "kind": "sacrifice",
                "predicate": { "types_any": ["creature"], "zones": ["battlefield"] },
                "requirements": null,
                "schema_version": 2
            },
            "reflexive_program": {
                "kind": "reflexive_trigger_program",
                "schema_version": 1,
                "mechanic_ids": ["cr-121-drawing-a-card"],
                "target_schema": null,
                "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }]
            }
        });
        let (rec, prog) = make_spell_ctx_data(vec![untargeted.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivatives = Vec::new();
        let lowered = lower_offer_optional_payment_with_w7(
            &ctx,
            untargeted.as_object().unwrap(),
            &[],
            &mut derivatives,
        )
        .expect("untargeted reflexive sacrifice should lower");
        assert!(matches!(
            lowered,
            Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: OptionalPaymentCost::Sacrifice { amount: 1, .. },
                mandatory: false,
                ref then_body,
                ref else_body,
            } if else_body.is_empty()
                && matches!(
                    then_body.as_slice(),
                    [Operation::ReflexiveTrigger {
                        controller: RecipientRef::Controller,
                        target_schema_present: false,
                        targets,
                        target_groups,
                        body,
                        paid_x_binding: false,
                        mechanic_ids,
                    }] if targets.is_empty() && target_groups.is_empty() && body == &vec![Operation::Draw { amount: 1 }]
                        && mechanic_ids == &vec!["cr-121-drawing-a-card".to_string()]
                )
        ));

        let targeted = json!({
            "op": "offer_optional_payment",
            "player": "$controller",
            "schema_version": 4,
            "payment": {
                "amount": 1,
                "kind": "sacrifice",
                "predicate": { "types_any": ["creature"], "zones": ["battlefield"] },
                "requirements": null,
                "schema_version": 2
            },
            "reflexive_program": {
                "kind": "reflexive_trigger_program",
                "schema_version": 1,
                "mechanic_ids": ["cr-115-targets"],
                "target_schema": { "categories": ["permanent"], "count": 1, "zones": ["battlefield"] },
                "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }]
            }
        });
        let targeted_lowered = lower_offer_optional_payment_with_w7(
            &ctx,
            targeted.as_object().unwrap(),
            &[],
            &mut derivatives,
        )
        .expect("targeted reflexive sacrifice should lower");
        assert!(matches!(
            targeted_lowered,
            Operation::OfferOptionalPayment {
                ref then_body,
                ref else_body,
                ..
            } if else_body.is_empty()
                && matches!(
                    then_body.as_slice(),
                    [Operation::ReflexiveTrigger {
                        target_schema_present: true,
                        targets,
                        target_groups,
                        ..
                    }] if targets.len() == 1 && target_groups.is_empty()
                )
        ));

        let modal_targeted = json!({
            "op": "offer_optional_payment",
            "player": "$controller",
            "schema_version": 4,
            "payment": {
                "amount": 1,
                "kind": "sacrifice",
                "predicate": { "types_any": ["creature"], "zones": ["battlefield"] },
                "requirements": null,
                "schema_version": 2
            },
            "reflexive_program": {
                "kind": "reflexive_trigger_program",
                "schema_version": 4,
                "mechanic_ids": ["cr-115-targets"],
                "target_schema": { "min_modes": 2, "max_modes": 2, "modes": {} },
                "effects": [{ "op": "draw", "player": "$controller", "count": 1, "private": true }]
            }
        });
        let err = lower_offer_optional_payment_with_w7(
            &ctx,
            modal_targeted.as_object().unwrap(),
            &[],
            &mut derivatives,
        )
        .unwrap_err();
        assert!(
            err.message.contains("target_schema"),
            "expected reflexive target_schema diagnostic, got: {}",
            err.message
        );
    }

    #[test]
    fn lower_choose_objects_with_w7_surfaces_copy_source_diagnostic() {
        let op = json!({
            "op": "choose_objects",
            "copy_source": "$context.event_spell_copy_source",
            "player": "$controller",
            "stack": "$context.stack",
            "counter_kinds_cast_copy": { "schema_version": 1 }
        });
        let (rec, prog) = make_spell_ctx_data(vec![op.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivatives = Vec::new();
        let err = lower_choose_objects_with_w7(
            &ctx,
            op.as_object().unwrap(),
            &[],
            &mut derivatives,
        )
        .unwrap_err();
        assert!(
            err.message.contains("Operation::CopyStackItem"),
            "expected CopyStackItem diagnostic, got: {}",
            err.message
        );
    }

    #[test]
    fn target_guard_condition_target_classification_and_fail_closed() {
        let target_schema = json!({
            "categories": ["permanent"],
            "controller_relation": "you",
            "count": 1,
            "types_any": ["creature"],
            "zones": ["battlefield"]
        });
        let controller_snow = json!({
            "op": "apply_if_public_condition",
            "schema_version": 16,
            "player": "$controller",
            "condition_target": "$target.0",
            "target_binding": target_schema.clone(),
            "condition": {
                "kind": "bound_preparation_condition",
                "schema_version": 1,
                "scope": "controller",
                "condition": {
                    "kind": "query_count_at_least",
                    "schema_version": 2,
                    "amount": 3,
                    "counter_name": null,
                    "predicate": null,
                    "quantity": {
                        "schema_version": 1,
                        "scope": "controller_zone",
                        "counter_name": null,
                        "exclude_attached_object": false,
                        "exclude_source": false,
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
                            "supertypes_all": ["snow"],
                            "tapped": null,
                            "token": null,
                            "types_all": [],
                            "types_any": [],
                            "zones": ["battlefield"]
                        }
                    }
                }
            },
            "effects": [
                { "op": "place_counters", "card": "$target.0", "counter": "+1/+1", "amount": 1, "source": "$source" }
            ],
            "otherwise_effects": [],
            "mechanic_ids": ["cr-122-counters"],
            "prefix_mechanic_ids": [],
            "otherwise_mechanic_ids": []
        });
        let (rec, mut prog) = make_spell_ctx_data(vec![controller_snow.clone()]);
        prog.abilities[0].target_schema = Some(target_schema.clone());
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivatives = Vec::new();
        let lowered = lower_conditional_base(
            &ctx,
            controller_snow.as_object().unwrap(),
            &[TargetRequirement::Creature],
            &[],
            &mut derivatives,
        )
        .expect("controller-scoped bound_preparation_condition should lower");
        assert!(matches!(
            lowered,
            Operation::Conditional {
                condition: EffectCondition::PublicCondition(_),
                ..
            }
        ));

        // Out-of-bounds target slot and non-target binding fail closed.
        let mut bad_slot = controller_snow.clone();
        bad_slot["condition_target"] = json!("$target.1");
        assert!(lower_conditional_base(
            &ctx,
            bad_slot.as_object().unwrap(),
            &[TargetRequirement::Creature],
            &[],
            &mut derivatives,
        )
        .is_err());

        let mut bad_ref = controller_snow.clone();
        bad_ref["condition_target"] = json!("$source");
        assert!(lower_conditional_base(
            &ctx,
            bad_ref.as_object().unwrap(),
            &[TargetRequirement::Creature],
            &[],
            &mut derivatives,
        )
        .is_err());

        // sv 16 target scope lowers source_entered_this_turn to PublicCondition::TargetEnteredThisTurn.
        let mut target_scope = controller_snow.clone();
        target_scope["condition"] = json!({
            "kind": "bound_preparation_condition",
            "schema_version": 1,
            "scope": "target",
            "condition": {
                "kind": "source_entered_this_turn",
                "schema_version": 1,
                "amount": null,
                "counter_name": null
            }
        });
        let lowered = lower_conditional_base(
            &ctx,
            target_scope.as_object().unwrap(),
            &[TargetRequirement::Creature],
            &[],
            &mut derivatives,
        )
        .expect("target source_entered_this_turn should lower");
        assert!(matches!(
            lowered,
            Operation::Conditional {
                condition: EffectCondition::PublicCondition(PublicCondition::TargetEnteredThisTurn { slot: 0 }),
                ..
            }
        ));

        // sv 16 night scope lowers to PublicCondition::IsNight.
        let mut night_scope = controller_snow;
        night_scope["condition"] = json!({
            "kind": "bound_preparation_condition",
            "schema_version": 1,
            "scope": "night",
            "condition": null
        });
        let lowered_night = lower_conditional_base(
            &ctx,
            night_scope.as_object().unwrap(),
            &[TargetRequirement::Creature],
            &[],
            &mut derivatives,
        )
        .expect("night scope should lower to PublicCondition::IsNight");
        assert!(matches!(
            lowered_night,
            Operation::Conditional {
                condition: EffectCondition::PublicCondition(PublicCondition::IsNight),
                ..
            }
        ));

        // sv 17 current_target_replacement_condition target & night scopes fail closed.
        let sv17_target = json!({
            "op": "apply_if_public_condition",
            "schema_version": 17,
            "player": "$controller",
            "condition_target": "$target.0",
            "target_binding": target_schema,
            "condition": {
                "kind": "current_target_replacement_condition",
                "schema_version": 1,
                "scope": "target",
                "queries_any": []
            },
            "effects": [],
            "otherwise_effects": []
        });
        let err = lower_conditional_base(
            &ctx,
            sv17_target.as_object().unwrap(),
            &[TargetRequirement::Creature],
            &[],
            &mut derivatives,
        )
        .unwrap_err();
        assert!(err.message.contains("PublicCondition::TargetMatches"));

        let mut sv17_night = sv17_target;
        sv17_night["condition"]["scope"] = json!("night");
        let err = lower_conditional_base(
            &ctx,
            sv17_night.as_object().unwrap(),
            &[TargetRequirement::Creature],
            &[],
            &mut derivatives,
        )
        .unwrap_err();
        assert!(err.message.contains("PublicCondition::IsNight"));

        // sv 40 target-relative counter/animate shapes fail closed naming TargetMatches.
        let sv40 = json!({
            "op": "apply_if_public_condition",
            "schema_version": 40,
            "player": "$controller",
            "condition_target": "$target.0",
            "condition": {
                "kind": "untap_then_subtype_counter",
                "subtype": "bear",
                "predicate": { "types_all": ["creature"], "subtypes_any": ["bear"], "zones": ["battlefield"] }
            },
            "effects": []
        });
        let err = lower_conditional_base(
            &ctx,
            sv40.as_object().unwrap(),
            &[TargetRequirement::Creature],
            &[],
            &mut derivatives,
        )
        .unwrap_err();
        assert!(err.message.contains("PublicCondition::TargetMatches"));
    }
}
