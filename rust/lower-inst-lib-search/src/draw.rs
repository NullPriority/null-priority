//! Wave 9 lowering helpers for draw, draw-each-player, dredge, and draw-replacement opcodes.
//!
//! Split verbatim from `w9_life_discard_draw.rs`.

#[allow(unused_imports)]
use np_card_program::artifacts::entry::DrawReplacementRuleExt;
#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde_json::{Map, Value};

use np_card_program::artifacts::TokenDefinition;
use np_card_program::artifacts::action_targets::{TargetGroup, TargetRequirement};
use np_card_program::artifacts::entry::{DrawReplacementRule, EntryRule};
use np_card_program::artifacts::instruction::Operation;
use np_card_program::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use np_card_program::artifacts::{AbilityKind, CounterKind};
use np_card_program::artifacts::recipient::RecipientRef;
use np_game_types::object::Zone;

use np_lowering_input::context::{LoweringContext, LoweringResult, err};
use np_lowering_input::input::AbilityIR;
use np_lowering_input::context::require_exact_keys_in_label as require_exact_keys;

use crate::mill_mill_draw_life::is_single_player_target;

fn req_str<'a>(map: &'a Map<String, Value>, key: &str, label: &str) -> LoweringResult<&'a str> {
    map.get(key)
        .ok_or_else(|| err(format!("{label} missing required field `{key}`")))?
        .as_str()
        .ok_or_else(|| err(format!("{label}.{key} must be a string")))
}

fn req_field<'a>(map: &'a Map<String, Value>, key: &str, label: &str) -> LoweringResult<&'a Value> {
    map.get(key)
        .ok_or_else(|| err(format!("{label} missing required field `{key}`")))
}

fn as_positive_u32(val: &Value) -> Option<u32> {
    let n = val.as_u64()?;
    if n == 0 || n > u64::from(i32::MAX as u32) {
        None
    } else {
        Some(n as u32)
    }
}

/// Callback type for `instructions::library_hand::death_combat_draw::lower`.
pub type DeathCombatDrawFn = dyn Fn(
    &LoweringContext<'_>,
    &Map<String, Value>,
    &[TargetRequirement],
) -> LoweringResult<Operation>;

/// Callback type for `instructions::damage_life::life_changes::reject_unrepresented_amount_kind`.
pub type RejectUnrepresentedAmountKindFn = dyn Fn(&Value, &str) -> LoweringResult<()>;

/// Callback type for `instructions::damage_life::life_changes::lower_dynamic_amount`.
pub type LowerDynamicAmountFn = dyn Fn(
    &LoweringContext<'_>,
    &[TargetRequirement],
    &Value,
    &str,
) -> LoweringResult<np_card_program::artifacts::quantity::AmountExpr>;

fn req_bool(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<bool> {
    map.get(key)
        .ok_or_else(|| err(format!("{label} missing required field `{key}`")))?
        .as_bool()
        .ok_or_else(|| err(format!("{label}.{key} must be a boolean")))
}

pub fn uses_source_death_counter(ctx: &LoweringContext<'_>, map: &Map<String, Value>) -> bool {
    ctx.current_ability.is_some_and(|ability| ability.event == "creature.dies.self")
        && map.get("count").and_then(Value::as_object).is_some_and(|count| {
            count.get("origin").and_then(Value::as_str) == Some("source_characteristic")
                && count.contains_key("counter_name")
        })
}

pub fn uses_paired_death_counter_loss(ctx: &LoweringContext<'_>) -> bool {
    ctx.current_ability.is_some_and(|ability| {
        ability.effects.first().and_then(Value::as_object)
            .is_some_and(|draw| uses_source_death_counter(ctx, draw))
    })
}

fn source_death_counter(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    index: usize,
) -> LoweringResult<CounterKind> {
    let invalid = || err("death counter result requires the exact untargeted battlefield self-death body");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    if ctx.schema_version < 6 || !targets.is_empty() || ctx.current_instruction_index != Some(index)
        || ctx.current_mode.is_some() || ctx.instruction_child_depth != 0
        || ability.event != "creature.dies.self" || ability.active_zone != "battlefield"
        || ability.event_condition.is_some()
        || !ctx.has_capability("trigger.event.normalized_zone_change")
        || !ctx.has_capability("zone.draw.library_to_hand")
        || !ctx.has_capability("quantity_expression.scalar_effect_amount")
        || ability.effects.get(index).and_then(Value::as_object) != Some(map)
    {
        return Err(invalid());
    }
    let draw = &ability.effects[0];
    let count = draw.get("count").ok_or_else(invalid)?;
    if draw != &serde_json::json!({"op":"draw","player":"$controller","private":true,"count":count}) {
        return Err(invalid());
    }
    let name = count.get("counter_name").and_then(Value::as_str).ok_or_else(invalid)?;
    let counter = match name {
        "age" => CounterKind::Age,
        "+1/+1" => CounterKind::PlusOnePlusOne,
        "-1/-1" => CounterKind::MinusOneMinusOne,
        "oil" => CounterKind::Oil,
        _ => return Err(err("unsupported counter for a source death draw")),
    };
    let binding = np_lower_queries::quantities::amount_binding_id(count)?;
    if count != &serde_json::json!({
        "binding_id":binding,"characteristic":null,"coefficient":1,"counter_name":name,
        "history_fact":null,"kind":"scalar_effect_amount","origin":"source_characteristic",
        "schema_version":2
    }) {
        return Err(invalid());
    }
    match ability.effects.as_slice() {
        [_] if binding.is_none() && index == 0 => Ok(counter),
        [_, loss] if counter == CounterKind::PlusOnePlusOne && binding.is_some()
            && ctx.has_capability("resolution.effect_sequence.fixed_controller")
            && ctx.has_capability("life.change.effect")
            && loss == &serde_json::json!({"op":"lose_life","player":"$controller","amount":count}) =>
        {
            Ok(counter)
        }
        _ => Err(err("death counter draw and life loss must bind one identical committed counter count")),
    }
}

pub fn lower_paired_death_counter_loss(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let counter = source_death_counter(ctx, map, targets, 1)?;
    Ok(Operation::LoseLifeForSourceDeathCounter { counter })
}

/// Lower `draw` into:
/// - [`Operation::Draw`] for `$controller` with fixed positive `count`
/// - [`Operation::DrawAmount`] for `$controller` with V6 dynamic `count`
/// - [`Operation::DrawFor`] for `$target.0` with V6 fixed positive `count`
///   and one announced player/opponent target.
///
/// Fails closed on `$context.player`, `$context.controller`, `$target_group.*`,
/// dynamic targeted draw, and unrepresented `count` descriptors.
pub fn lower_draw_w9(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    lower_death_combat_draw: &DeathCombatDrawFn,
    reject_unrepresented_amount_kind: &RejectUnrepresentedAmountKindFn,
    lower_dynamic_amount: &LowerDynamicAmountFn,
) -> LoweringResult<Operation> {
    if map.contains_key("attacking_death_branch") {
        return lower_death_combat_draw(ctx, map, targets);
    }
    if uses_source_death_counter(ctx, map) {
        let counter = source_death_counter(ctx, map, targets, 0)?;
        return Ok(Operation::DrawForSourceDeathCounter { counter });
    }
    if ctx.schema_version >= 6 && np_lowering_input::context::is_spell_source(ctx)
        && targets == [TargetRequirement::OpponentPlayer]
        && ctx.has_capability("quantity_expression.target_player_hand_count")
        && serde_json::json!({"op":"draw","player":"$controller","private":true,
            "count":{"kind":"scalar_effect_amount","schema_version":22,"origin":"target_opponent_hand_excess",
                "binding_id":null,"characteristic":null,"history_fact":null,"coefficient":1}
        }).as_object() == Some(map)
    {
        return Ok(Operation::DrawTargetOpponentHandSurplus);
    }
    if map.contains_key("controller_upkeep_hand_refill")
        || map.contains_key("controller_end_step_hand_refill")
    {
        return lower_controller_hand_refill(ctx, map, targets);
    }
    if map.contains_key("draw_off_turn_cast_controller") {
        return lower_off_turn_cast_draw(ctx, map, targets);
    }
    if map.contains_key("committed_noncombat_opponent_draw_version") {
        return lower_noncombat_damage_draw(ctx, map, targets);
    }
    if map.contains_key("private") {
        require_exact_keys(map, &["op", "player", "count", "private"], "draw")?;
        if !req_bool(map, "private", "draw")? {
            return Err(err("draw instruction requires `private: true`"));
        }
    } else if ctx.schema_version >= 6 {
        require_exact_keys(map, &["op", "player", "count"], "draw")?;
    } else {
        return Err(err("draw instruction requires `private: true`"));
    }
    if req_str(map, "op", "draw")? != "draw" {
        return Err(err("draw op mismatch"));
    }

    let player = req_field(map, "player", "draw")?;
    if player.is_object() {
        return Err(err(
            "draw with object `player` requires the exact preceding nonland exile_permanent path",
        ));
    }
    let player_str = player
        .as_str()
        .ok_or_else(|| err("draw.player must be a string"))?;
    let count_val = req_field(map, "count", "draw")?;

    match player_str {
        "$context.player" if targets.is_empty() && ctx.current_instruction_index == Some(0)
            && ctx.instruction_child_depth == 0 && ctx.current_ability.is_some_and(|ab| {
                np_lower_triggers::combat::player_attacked::grouped_opponent_life_trigger(ctx.schema_version, ab)
                    && ab.effects[0].as_object() == Some(map)
            }) => Ok(Operation::DrawFor { amount: 1, recipient: RecipientRef::ContextPlayer }),
        "$controller" => {
            let bounded = if ctx.schema_version == 1 {
                targets.is_empty()
            } else {
                targets.len() <= 1
            };
            if !bounded {
                return Err(err("draw requires `$controller` and bounded target scope"));
            }
            if let Some(amount) = as_positive_u32(count_val) {
                return Ok(Operation::Draw { amount });
            }
            if ctx.schema_version < 6 {
                return Err(err("dynamic draw `count` requires schema version 6+"));
            }
            if let Some(ability) = ctx.current_ability
                && ability.event == "activate"
                && ability.active_zone == "battlefield"
                && targets.is_empty()
                && ctx.has_capability("activation.mana_cost.announced_x")
                && ctx.has_capability("quantity_expression.declared_effect_amount")
                && count_val == &serde_json::json!({
                    "kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": 1
                })
            {
                // The catalog separately checks this same cost against the handler
                // and binds CostSpec.x_units when the activation is announced.
                let cost = ability.cost_schema.as_ref().and_then(Value::as_object)
                    .ok_or_else(|| err("activation draw X requires an announced mana cost"))?;
                let spec = np_lower_costs::costs::announced_x::parse_announced_x_activation_cost(
                    ctx.schema_version, cost,
                )?;
                if spec.announced_x_symbols == 0 {
                    return Err(err("activation draw X requires a positive X symbol count"));
                }
                use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef};
                return Ok(Operation::DrawAmount {
                    amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                });
            }
            reject_unrepresented_amount_kind(count_val, "draw.count")?;
            let amount = lower_dynamic_amount(ctx, targets, count_val, "draw.count")?;
            Ok(Operation::DrawAmount { amount })
        }
        "$target.0" => {
            if ctx.schema_version < 6 {
                return Err(err(
                    "targeted draw (`$target.0`) requires schema version 6+",
                ));
            }
            if !is_single_player_target(targets) {
                return Err(err(
                    "targeted draw (`$target.0`) requires one announced player or opponent target",
                ));
            }
            if count_val.is_object() {
                reject_unrepresented_amount_kind(count_val, "draw.count")?;
                return Err(err(
                    "dynamic targeted draw (`$target.0`) requires a new Operation::DrawForAmount variant",
                ));
            }
            let amount = as_positive_u32(count_val).ok_or_else(|| {
                err("targeted draw (`$target.0`) requires a positive fixed integer `count`")
            })?;
            Ok(Operation::DrawFor {
                amount,
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
            })
        }
        other => Err(err(format!(
            "draw player binding `{other}` is not yet supported"
        ))),
    }
}

fn lower_controller_hand_refill(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::quantity::{
        AmountArithmetic, AmountExpr, ObjectRead, QueryDomain, QueryQuantity, QueryReduction,
    };
    if ctx.schema_version < 6 || ctx.current_instruction_index != Some(0)
        || ctx.instruction_child_depth != 0 || ctx.current_mode.is_some() || !targets.is_empty()
    {
        return Err(err("hand refill requires one untargeted controller draw at its authored step"));
    }
    let (_, limit) = ctx.current_ability.filter(|ability| {
        ability.effects.first().and_then(Value::as_object) == Some(map)
    }).and_then(np_lower_triggers::steps_and_draw::controller_hand_refill)
        .ok_or_else(|| err("refill draw and intervening hand threshold must match"))?;
    Ok(Operation::DrawAmount {
        amount: AmountExpr::Adjusted {
            expr: Box::new(AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::ControllerHandCount,
                    predicate: ObjectPredicate { zones: vec![Zone::Hand], ..Default::default() },
                    reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            }),
            arithmetic: AmountArithmetic { multiplier: -1, offset: limit, ..Default::default() },
        },
    })
}

fn exact_event_draw(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    event: &str,
    condition: &Value,
    capability: &str,
) -> bool {
    ctx.schema_version >= 6
        && ctx.current_instruction_index == Some(0)
        && ctx.instruction_child_depth == 0
        && ctx.current_mode.is_none()
        && targets.is_empty()
        && ctx.has_capability(capability)
        && ctx.has_capability("zone.draw.library_to_hand")
        && ctx.current_ability.is_some_and(|ability| {
            ability.event == event
                && ability.active_zone == "battlefield"
                && ability.event_condition.as_ref() == Some(condition)
                && ability.effects.len() == 1
                && ability.effects[0].as_object() == Some(map)
        })
}

fn lower_off_turn_cast_draw(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let condition = serde_json::json!({
        "field": "controller", "op": "ne", "value": "$active_player"
    });
    let expected = serde_json::json!({
        "count": 1, "draw_off_turn_cast_controller": 1, "op": "draw",
        "player": "$context.controller", "private": true
    });
    if expected.as_object() != Some(map)
        || !exact_event_draw(ctx, map, targets, "spell.cast", &condition,
            "resolution.event_player.fixed_result")
    {
        return Err(err("off-turn cast draw requires one private draw for the committed off-turn caster"));
    }
    Ok(Operation::DrawFor {
        amount: 1,
        recipient: RecipientRef::ContextPlayer,
    })
}

fn lower_noncombat_damage_draw(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef};

    let condition = serde_json::json!({"all": [
        {"field": "source_controller", "op": "eq", "value": "$source.controller"},
        {"field": "target_kind", "op": "eq", "value": "player"},
        {"field": "target", "op": "ne", "value": "$source.controller"},
        {"field": "combat", "op": "eq", "value": false}
    ]});
    let expected = serde_json::json!({
        "committed_noncombat_opponent_draw_version": 1,
        "count": {
            "binding_id": null, "characteristic": null, "coefficient": 1,
            "history_fact": null, "kind": "scalar_effect_amount",
            "origin": "committed_event_amount", "schema_version": 1
        },
        "op": "draw", "player": "$controller", "private": true
    });
    if expected.as_object() != Some(map)
        || !exact_event_draw(ctx, map, targets, "damage.dealt", &condition,
            "trigger.result.controlled_noncombat_damage_private_draw")
        || !ctx.has_capability("quantity_expression.scalar_effect_amount")
    {
        return Err(err("committed damage draw requires controlled noncombat damage dealt to an opponent"));
    }
    Ok(Operation::DrawAmount {
        amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount),
    })
}

// ============================================================================
// 3. draw_each_player -> DrawEachPlayer | DrawEachPlayerAmount | Sequence
// ============================================================================

/// Lower `draw_each_player` into:
/// - [`Operation::DrawEachPlayer`] (fixed positive `count`, empty targets)
/// - [`Operation::DrawEachPlayerAmount`] (dynamic `count`, empty targets)
/// - [`Operation::Sequence`] of `Draw` + `DrawFor` when `players` is
///   `["$controller", "$target.0"]` with one `OpponentPlayer` target.
pub fn lower_draw_each_player_w9(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    reject_unrepresented_amount_kind: &RejectUnrepresentedAmountKindFn,
    lower_dynamic_amount: &LowerDynamicAmountFn,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("draw_each_player requires schema version 6+"));
    }
    if req_str(map, "op", "draw_each_player")? != "draw_each_player" {
        return Err(err("draw_each_player op mismatch"));
    }

    if map.contains_key("scope") {
        let scope = req_str(map, "scope", "draw_each_player")?;
        if let Some(private_val) = map.get("private") {
            if private_val.as_bool() != Some(true) {
                return Err(err(
                    "draw_each_player requires `private: true` when specified",
                ));
            }
        }
        return match scope {
            "controller_opponents" => {
                if !targets.is_empty() {
                    return Err(err(
                        "draw_each_player scope `controller_opponents` does not accept targets",
                    ));
                }
                for key in map.keys() {
                    if !matches!(key.as_str(), "op" | "count" | "scope" | "private") {
                        return Err(err(format!(
                            "draw_each_player field `{key}` is not supported with scope `controller_opponents`"
                        )));
                    }
                }
                let count_val = req_field(map, "count", "draw_each_player")?;
                let amount = as_positive_u32(count_val).ok_or_else(|| {
                    err("draw_each_player scope `controller_opponents` requires a positive fixed integer `count`")
                })?;
                Ok(Operation::DrawFor {
                    amount,
                    recipient: RecipientRef::Opponents,
                })
            }
            "controller_and_opponents" => {
                if !targets.is_empty() {
                    return Err(err(
                        "draw_each_player scope `controller_and_opponents` does not accept targets",
                    ));
                }
                for key in map.keys() {
                    if !matches!(
                        key.as_str(),
                        "op" | "count" | "controller_count" | "scope" | "private"
                    ) {
                        return Err(err(format!(
                            "draw_each_player field `{key}` is not supported with scope `controller_and_opponents`"
                        )));
                    }
                }
                let opponent_amount = as_positive_u32(req_field(map, "count", "draw_each_player")?)
                    .ok_or_else(|| {
                        err("draw_each_player scope `controller_and_opponents` requires a positive fixed integer `count`")
                    })?;
                let controller_amount =
                    as_positive_u32(req_field(map, "controller_count", "draw_each_player")?)
                        .ok_or_else(|| {
                            err("draw_each_player scope `controller_and_opponents` requires a positive fixed integer `controller_count`")
                        })?;
                Ok(Operation::DrawControllerAndOpponents {
                    controller_amount,
                    opponent_amount,
                })
            }
            _ => Err(err(format!(
                "draw_each_player scope `{scope}` is not yet representable on Operation::DrawEachPlayer"
            ))),
        };
    }
    if map.contains_key("creature_control_draw_query") {
        if !targets.is_empty() {
            return Err(err(
                "creature_control_draw_query draw_each_player does not accept targets",
            ));
        }
        if let Some(private_val) = map.get("private") {
            if private_val.as_bool() != Some(true) {
                return Err(err(
                    "draw_each_player requires `private: true` when specified",
                ));
            }
        }
        for key in map.keys() {
            if !matches!(
                key.as_str(),
                "op" | "count" | "creature_control_draw_query" | "private"
            ) {
                return Err(err(format!(
                    "draw_each_player field `{key}` is not supported with `creature_control_draw_query`"
                )));
            }
        }
        let amount = as_positive_u32(req_field(map, "count", "draw_each_player")?).ok_or_else(
            || err("creature_control_draw_query draw_each_player requires a positive fixed integer `count`"),
        )?;
        let query_val = req_field(map, "creature_control_draw_query", "draw_each_player")?;
        let predicate = np_lower_queries::predicates::lower_object_predicate(
            query_val,
            &[Zone::Battlefield],
            ControllerRelation::Any,
            false,
            ctx.schema_version,
            true,
            false,
        )?;
        // Match the two qualified creature queries emitted by creature_control_draw_wipe.
        // The generic object parser supplies battlefield defaults even for an empty map.
        use np_card_program::artifacts::{CardType, object_predicate::PowerBound};
        let expected = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            power: predicate.power,
            minimum_color_count: predicate.minimum_color_count,
            ..ObjectPredicate::default()
        };
        if amount != 1
            || map.get("private").and_then(Value::as_bool) != Some(true)
            || query_val.get("zones") != Some(&serde_json::json!(["battlefield"]))
            || predicate != expected
            || !matches!(
                (predicate.power, predicate.minimum_color_count),
                (Some(PowerBound::AtLeast(_)), None) | (None, Some(2))
            )
        {
            return Err(err(
                "creature_control_draw_query requires one private draw and a battlefield creature power or multicolor threshold",
            ));
        }
        predicate.validate().map_err(|e| err(e.to_string()))?;
        return Ok(Operation::DrawFor {
            amount,
            recipient: RecipientRef::BattlefieldControllers { predicate },
        });
    }
    if map.contains_key("controls_permanent_named") {
        if !targets.is_empty() {
            return Err(err(
                "controls_permanent_named draw_each_player does not accept targets",
            ));
        }
        if let Some(private_val) = map.get("private") {
            if private_val.as_bool() != Some(true) {
                return Err(err(
                    "draw_each_player requires `private: true` when specified",
                ));
            }
        }
        for key in map.keys() {
            if !matches!(
                key.as_str(),
                "op" | "count" | "controls_permanent_named" | "private"
            ) {
                return Err(err(format!(
                    "draw_each_player field `{key}` is not supported with `controls_permanent_named`"
                )));
            }
        }
        let name = req_str(map, "controls_permanent_named", "draw_each_player")?;
        if name.is_empty() || name.trim() != name || name.contains('\n') || name.contains('\r') {
            return Err(err(
                "draw_each_player.controls_permanent_named must be a nonempty trimmed single-line string",
            ));
        }
        let amount = as_positive_u32(req_field(map, "count", "draw_each_player")?).ok_or_else(
            || err("controls_permanent_named draw_each_player requires a positive fixed integer `count`"),
        )?;
        let predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            literal_name: Some(name.to_string()),
            ..ObjectPredicate::default()
        };
        predicate.validate().map_err(|e| err(e.to_string()))?;
        return Ok(Operation::DrawFor {
            amount,
            recipient: RecipientRef::BattlefieldControllers { predicate },
        });
    }
    if map.contains_key("first_multicolored_cast_other_draw") {
        if !targets.is_empty() {
            return Err(err(
                "first_multicolored_cast_other_draw draw_each_player does not accept targets",
            ));
        }
        if !ctx
            .current_ability
            .is_some_and(|ab| ab.event == "spell.cast")
        {
            return Err(err(
                "first_multicolored_cast_other_draw requires a `spell.cast` trigger",
            ));
        }
        if let Some(private_val) = map.get("private") {
            if private_val.as_bool() != Some(true) {
                return Err(err(
                    "draw_each_player requires `private: true` when specified",
                ));
            }
        }
        for key in map.keys() {
            if !matches!(
                key.as_str(),
                "op" | "count" | "first_multicolored_cast_other_draw" | "private"
            ) {
                return Err(err(format!(
                    "draw_each_player field `{key}` is not supported with `first_multicolored_cast_other_draw`"
                )));
            }
        }
        if req_field(map, "first_multicolored_cast_other_draw", "draw_each_player")?.as_u64()
            != Some(1)
        {
            return Err(err(
                "draw_each_player.first_multicolored_cast_other_draw must be 1",
            ));
        }
        let amount = as_positive_u32(req_field(map, "count", "draw_each_player")?).ok_or_else(
            || err("first_multicolored_cast_other_draw requires a positive fixed integer `count`"),
        )?;
        return Ok(Operation::DrawFor {
            amount,
            recipient: RecipientRef::ContextPlayerOpponents,
        });
    }

    if let Some(private_val) = map.get("private") {
        if private_val.as_bool() != Some(true) {
            return Err(err(
                "draw_each_player requires `private: true` when specified",
            ));
        }
    }
    for key in map.keys() {
        if !matches!(key.as_str(), "op" | "count" | "players" | "private") {
            return Err(err(format!(
                "draw_each_player field `{key}` is not supported"
            )));
        }
    }

    let count_val = req_field(map, "count", "draw_each_player")?;
    let has_players = map.contains_key("players");

    if !has_players && targets.is_empty() {
        if let Some(amount) = as_positive_u32(count_val) {
            return Ok(Operation::DrawEachPlayer { amount });
        }
        reject_unrepresented_amount_kind(count_val, "draw_each_player.count")?;
        let amount = lower_dynamic_amount(ctx, targets, count_val, "draw_each_player.count")?;
        return Ok(Operation::DrawEachPlayerAmount { amount });
    }

    if has_players {
        let players = req_field(map, "players", "draw_each_player")?;
        if let Some(players_obj) = players.as_object() {
            if targets.is_empty()
                && players_obj.len() == 2
                && players_obj.get("kind").and_then(Value::as_str)
                    == Some("death_controller_opponents")
                && players_obj.get("schema_version").and_then(Value::as_u64) == Some(1)
            {
                if !ctx
                    .current_ability
                    .is_some_and(|ab| ab.event == "creature.dies")
                {
                    return Err(err(
                        "draw_each_player `death_controller_opponents` requires a `creature.dies` trigger",
                    ));
                }
                let amount = as_positive_u32(count_val).ok_or_else(|| {
                    err("death_controller_opponents draw_each_player requires a positive fixed integer `count`")
                })?;
                return Ok(Operation::DrawFor {
                    amount,
                    recipient: RecipientRef::ContextPlayerOpponents,
                });
            }
            return Err(err(
                "draw_each_player uses an unrepresented object `players` descriptor",
            ));
        }
        if let Some(player_str) = players.as_str() {
            if player_str == "$targets" {
                return Err(err(
                    "draw_each_player with `players: \"$targets\"` is not yet supported",
                ));
            }
            if player_str.starts_with("$target_group.") {
                return Err(err(format!(
                    "draw_each_player with `players: \"{player_str}\"` requires Operation::DrawFor with RecipientRef::AnnouncedPlayerSet admission in effects/admission.rs"
                )));
            }
        }
        let arr = players
            .as_array()
            .ok_or_else(|| err("draw_each_player.players must be an array"))?;
        match arr
            .iter()
            .map(Value::as_str)
            .collect::<Option<Vec<_>>>()
            .as_deref()
        {
            Some(["$controller"]) if targets.len() <= 1 => {
                if let Some(amount) = as_positive_u32(count_val) {
                    return Ok(Operation::Draw { amount });
                }
                reject_unrepresented_amount_kind(count_val, "draw_each_player.count")?;
                let amount =
                    lower_dynamic_amount(ctx, targets, count_val, "draw_each_player.count")?;
                return Ok(Operation::DrawAmount { amount });
            }
            Some(["$target.0"]) if is_single_player_target(targets) => {
                if count_val.is_object() {
                    reject_unrepresented_amount_kind(count_val, "draw_each_player.count")?;
                    return Err(err(
                        "dynamic targeted draw_each_player requires a new Operation::DrawForAmount variant",
                    ));
                }
                let amount = as_positive_u32(count_val).ok_or_else(|| {
                    err("targeted draw_each_player requires a positive fixed integer `count`")
                })?;
                return Ok(Operation::DrawFor {
                    amount,
                    recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                });
            }
            Some(["$controller", "$target.0"]) if is_single_player_target(targets) => {
                if count_val.is_object() {
                    reject_unrepresented_amount_kind(count_val, "draw_each_player.count")?;
                    return Err(err(
                        "dynamic two-player draw_each_player requires a new Operation::DrawForAmount variant",
                    ));
                }
                let amount = as_positive_u32(count_val).ok_or_else(|| {
                    err("two-player draw_each_player requires a positive fixed integer `count`")
                })?;
                return Ok(Operation::Sequence {
                    body: vec![
                        Operation::Draw { amount },
                        Operation::DrawFor {
                            amount,
                            recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                        },
                    ],
                });
            }
            Some(["$target.0", "$controller"]) if is_single_player_target(targets) => {
                if count_val.is_object() {
                    reject_unrepresented_amount_kind(count_val, "draw_each_player.count")?;
                    return Err(err(
                        "dynamic two-player draw_each_player requires a new Operation::DrawForAmount variant",
                    ));
                }
                let amount = as_positive_u32(count_val).ok_or_else(|| {
                    err("two-player draw_each_player requires a positive fixed integer `count`")
                })?;
                return Ok(Operation::Sequence {
                    body: vec![
                        Operation::DrawFor {
                            amount,
                            recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                        },
                        Operation::Draw { amount },
                    ],
                });
            }
            _ => {}
        }
    }

    Err(err(
        "draw_each_player uses an unrepresented player scope or target binding",
    ))
}

/// Group-aware `draw_each_player` lowering for `$target_group.target_<N>` and
/// single-group `$targets` player target sets (e.g. *Huddle Up*,
/// *Gleaming Splendor*, *Jace, Memory Adept*).
pub fn lower_draw_each_player_with_groups(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    target_groups: &[TargetGroup],
    derivatives: &mut Vec<TokenDefinition>,
    reject_unrepresented_amount_kind: &RejectUnrepresentedAmountKindFn,
    lower_dynamic_amount: &LowerDynamicAmountFn,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("draw_each_player requires schema version 6+"));
    }
    if req_str(map, "op", "draw_each_player")? != "draw_each_player" {
        return Err(err("draw_each_player op mismatch"));
    }
    if targets.is_empty() && !target_groups.is_empty() {
        if let Some(private_val) = map.get("private") {
            if private_val.as_bool() != Some(true) {
                return Err(err(
                    "draw_each_player requires `private: true` when specified",
                ));
            }
        }
        if let Some(players_str) = map.get("players").and_then(Value::as_str) {
            if players_str == "$targets" || players_str.starts_with("$target_group.") {
                for key in map.keys() {
                    if !matches!(key.as_str(), "op" | "count" | "players" | "private") {
                        return Err(err(format!(
                            "draw_each_player field `{key}` is not supported"
                        )));
                    }
                }
                let count_val = req_field(map, "count", "draw_each_player")?;
                if count_val.is_object() {
                    reject_unrepresented_amount_kind(count_val, "draw_each_player.count")?;
                    return Err(err(
                        "dynamic grouped draw_each_player requires a DrawForAmount variant",
                    ));
                }
                let amount = as_positive_u32(count_val).ok_or_else(|| {
                    err("grouped draw_each_player requires a positive fixed integer `count`")
                })?;
                let group_id = if players_str == "$targets" {
                    if target_groups.len() != 1 {
                        return Err(err(
                            "draw_each_player `players: $targets` requires exactly one target group",
                        ));
                    }
                    target_groups[0].id.0
                } else {
                    let suffix = players_str
                        .strip_prefix("$target_group.target_")
                        .ok_or_else(|| {
                            err(format!(
                                "unsupported draw_each_player target group binding `{players_str}`"
                            ))
                        })?;
                    let parsed: u16 = suffix.parse().map_err(|_| {
                        err(format!(
                            "invalid draw_each_player target group id `{players_str}`"
                        ))
                    })?;
                    if suffix != parsed.to_string() {
                        return Err(err(format!(
                            "non-canonical draw_each_player target group id `{players_str}`"
                        )));
                    }
                    parsed
                };
                let Some(group) = target_groups.iter().find(|g| g.id.0 == group_id) else {
                    return Err(err(format!(
                        "draw_each_player references missing target group {group_id}"
                    )));
                };
                if !matches!(
                    group.requirement,
                    TargetRequirement::Player | TargetRequirement::OpponentPlayer
                ) {
                    return Err(err(format!(
                        "draw_each_player target group {group_id} must target players"
                    )));
                }
                return Ok(Operation::DrawFor {
                    amount,
                    recipient: RecipientRef::AnnouncedPlayerSet { group: group_id },
                });
            }
        }
    }
    lower_draw_each_player_w9(
        ctx,
        map,
        targets,
        derivatives,
        reject_unrepresented_amount_kind,
        lower_dynamic_amount,
    )
}

// ============================================================================
// 4. lose_life -> Operation::LifeBatch
// ============================================================================

/// Gap handler for opcode-level `dredge` (CR 702.52; 14-card cluster in corpus,
/// 16 oracle matches including *Shenanigans*, *Golgari Brownscale*, *Darkblast*,
/// *Golgari Grave-Troll*, *Nightmare Void*, *Shambling Shell*, *Grave-Shell Scarab*).
///
/// Static dredge is already represented by
/// [`DrawReplacementRule::Dredge`] inside [`EntryRule::DrawReplacement`] and is
/// lowered by [`try_lower_draw_replacement`] via `replacement.draw.dredge.v1`.
/// This effect-instruction opcode path fails closed because dredge is a static
/// graveyard replacement ability, not an [`Operation`].
pub fn lower_dredge_gap(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let amount = map
        .get("amount")
        .or_else(|| map.get("count"))
        .and_then(Value::as_u64)
        .map(|n| n.to_string())
        .unwrap_or_else(|| "unknown".to_string());
    Err(err(format!(
        "dredge (amount={amount}) cannot be lowered as an effect Operation; use static handler `replacement.draw.dredge.v1` -> EntryRule::DrawReplacement(DrawReplacementRule::Dredge {{ mill_count }})"
    )))
}

/// Gap handler for opcode-level draw-result multiply/win replacements (9-card
/// cluster in corpus, e.g. *Teferi's Ageless Insight*, *Phial of Galadriel*,
/// *Ormos, Archive Keeper*, empty-library win-the-game replacements).
///
/// Static multiply and empty-library-win replacements are already represented by
/// [`DrawReplacementRule::MultiplyDraws`] and [`DrawReplacementRule::WinEmptyLibrary`]
/// inside [`EntryRule::DrawReplacement`] and are lowered by
/// [`try_lower_draw_replacement`] via `replacement.draw.result.*`.
/// This effect-instruction opcode path fails closed because these rules are
/// static replacement abilities, not an [`Operation`].
pub fn lower_draw_result_replacement_gap(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = map
        .get("op")
        .and_then(Value::as_str)
        .unwrap_or("draw_replacement");
    let kind = map
        .get("kind")
        .and_then(Value::as_str)
        .unwrap_or("unknown");
    Err(err(format!(
        "{op} (kind=`{kind}`) cannot be lowered as an effect Operation; static multiply/empty-library-win replacements use EntryRule::DrawReplacement (DrawReplacementRule::MultiplyDraws / WinEmptyLibrary) via `replacement.draw.result.*`"
    )))
}

// ============================================================================
// Static draw replacement handlers -> AbilityKind::Entry(DrawReplacement)
// ============================================================================

const HANDLER_DRAW_DREDGE_V1: &str = "replacement.draw.dredge.v1";

const HANDLER_DRAW_MULTIPLY_V1: &str = "replacement.draw.result.multiply.v1";

const HANDLER_DRAW_MULTIPLY_AFTER_FIRST_V1: &str = "replacement.draw.result.multiply_after_first.v1";

const HANDLER_DRAW_EXILE_TOP_TURN_PLAY: &str = "replacement.draw.result.exile_top_turn_play.v1";
const HANDLER_DRAW_WIN_EMPTY_LIBRARY_V1: &str = "replacement.draw.result.win_empty_library.v1";

fn req_obj<'a>(
    map: &'a Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<&'a Map<String, Value>> {
    req_field(map, key, label)?
        .as_object()
        .ok_or_else(|| err(format!("{label}.{key} must be an object")))
}

pub fn lower_draw_limit(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> LoweringResult<AbilityKind> {
    use serde_json::json;
    let invalid = || err("draw limit requires its exact battlefield restriction and affected relation");
    if ctx.schema_version < 6 || ability.event != "draw.permission" || ability.active_zone != "battlefield"
        || !ability.has_capability("zone.draw.library_to_hand")
        || !ability.effects.is_empty() || !ability.modes.is_empty()
        || ability.target_schema.is_some() || ability.cost_schema.is_some()
        || ability.event_condition.is_some() || ability.trigger_limit.is_some()
    {
        return Err(invalid());
    }
    let [handler] = ability.handlers.as_slice() else { return Err(invalid()); };
    let opponents_only = match handler.get("condition")
        .and_then(|condition| condition.get("affected_player_relation"))
        .and_then(Value::as_str)
    {
        Some("any") => false,
        Some("opponent") => true,
        _ => return Err(invalid()),
    };
    if handler != &json!({
        "condition":{"affected_player_relation":if opponents_only { "opponent" } else { "any" }},
        "event":"draw.permission",
        "handler_id":"restriction.draw.maximum-per-turn.v1",
        "restriction":{"maximum_per_turn":1},
        "schema_version":1
    }) {
        return Err(invalid());
    }
    Ok(AbilityKind::Entry { rule: EntryRule::DrawLimit { opponents_only } })
}

/// Lower the four schema-v6 static draw-replacement handlers into
/// [`AbilityKind::Entry`] with [`EntryRule::DrawReplacement`].
///
/// Returns `Ok(None)` when `ability` does not have a single draw-replacement
/// handler matching one of the four admitted handler IDs. Once matched, all
/// schema version, zone, event, and field checks fail closed.
pub fn try_lower_draw_replacement(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.handlers.len() != 1 {
        return Ok(None);
    }
    let Some(handler_id) = ability.handlers[0]
        .get("handler_id")
        .and_then(Value::as_str)
    else {
        return Ok(None);
    };
    if !matches!(
        handler_id,
        HANDLER_DRAW_DREDGE_V1
            | HANDLER_DRAW_MULTIPLY_V1
            | HANDLER_DRAW_MULTIPLY_AFTER_FIRST_V1
            | HANDLER_DRAW_EXILE_TOP_TURN_PLAY
            | HANDLER_DRAW_WIN_EMPTY_LIBRARY_V1
    ) {
        return Ok(None);
    }

    if ctx.schema_version < 6 {
        return Err(err(format!("{handler_id} requires schema version 6+")));
    }

    let map = ability.handlers[0]
        .as_object()
        .ok_or_else(|| err(format!("{handler_id} handler must be an object")))?;
    if ability.event != "draw" {
        return Err(err(format!(
            "{handler_id} requires ability event `draw`, got `{}`",
            ability.event
        )));
    }
    if req_str(map, "event", handler_id)? != "draw" {
        return Err(err(format!("{handler_id} requires handler event `draw`")));
    }
    if req_field(map, "schema_version", handler_id)?.as_u64() != Some(1) {
        return Err(err(format!("{handler_id} requires `schema_version: 1`")));
    }

    let rule = match handler_id {
        HANDLER_DRAW_DREDGE_V1 => {
            if ability.active_zone != "graveyard" {
                return Err(err(format!(
                    "{handler_id} requires active_zone `graveyard`, got `{}`",
                    ability.active_zone
                )));
            }
            require_exact_keys(
                map,
                &["event", "handler_id", "modification", "schema_version"],
                handler_id,
            )?;
            let mod_label = format!("{handler_id}.modification");
            let modification = req_obj(map, "modification", handler_id)?;
            require_exact_keys(modification, &["mill_count"], &mod_label)?;
            let mill_count = as_positive_u32(req_field(modification, "mill_count", &mod_label)?)
                .ok_or_else(|| err(format!("{mod_label}.mill_count must be a positive integer")))?;
            DrawReplacementRule::Dredge { mill_count }
        }
        HANDLER_DRAW_MULTIPLY_V1 | HANDLER_DRAW_MULTIPLY_AFTER_FIRST_V1 => {
            if ability.active_zone != "battlefield" {
                return Err(err(format!(
                    "{handler_id} requires active_zone `battlefield`, got `{}`",
                    ability.active_zone
                )));
            }
            require_exact_keys(
                map,
                &[
                    "condition",
                    "event",
                    "handler_id",
                    "modification",
                    "schema_version",
                ],
                handler_id,
            )?;
            let cond_label = format!("{handler_id}.condition");
            let condition = req_obj(map, "condition", handler_id)?;
            require_exact_keys(condition, &["affected_player_relation"], &cond_label)?;
            if req_str(condition, "affected_player_relation", &cond_label)? != "source_controller" {
                return Err(err(format!(
                    "{cond_label}.affected_player_relation must be `source_controller`"
                )));
            }
            let mod_label = format!("{handler_id}.modification");
            let modification = req_obj(map, "modification", handler_id)?;
            require_exact_keys(modification, &["factor"], &mod_label)?;
            let factor = as_positive_u32(req_field(modification, "factor", &mod_label)?)
                .ok_or_else(|| err(format!("{mod_label}.factor must be a positive integer")))?;
            DrawReplacementRule::MultiplyDraws {
                factor,
                after_first_in_own_draw_step: handler_id == HANDLER_DRAW_MULTIPLY_AFTER_FIRST_V1,
            }
        }
        HANDLER_DRAW_EXILE_TOP_TURN_PLAY => {
            if ability.active_zone != "battlefield" || !ability.effects.is_empty()
                || !ability.modes.is_empty() || ability.target_schema.is_some()
                || ability.cost_schema.is_some() || ability.trigger_limit.is_some()
                || ability.destination.is_some() || ability.event_condition.is_some()
                || !ability.has_capability("zone.draw.replacement.exile_top_turn_play")
                || ability.handlers[0] != serde_json::json!({
                    "handler_id":HANDLER_DRAW_EXILE_TOP_TURN_PLAY, "event":"draw","schema_version":1,
                    "condition":{"affected_player_relation":"source_controller"},
                    "modification":{"operation":"exile_top_for_turn_play"}
                })
            {
                return Err(err("draw exile requires the exact controller turn-play replacement"));
            }
            DrawReplacementRule::ExileTopTwoForTurnPlay
        }
        HANDLER_DRAW_WIN_EMPTY_LIBRARY_V1 => {
            if ability.active_zone != "battlefield" {
                return Err(err(format!(
                    "{handler_id} requires active_zone `battlefield`, got `{}`",
                    ability.active_zone
                )));
            }
            require_exact_keys(
                map,
                &[
                    "condition",
                    "event",
                    "handler_id",
                    "modification",
                    "requires_complete_card_program",
                    "schema_version",
                ],
                handler_id,
            )?;
            if !req_bool(map, "requires_complete_card_program", handler_id)? {
                return Err(err(format!(
                    "{handler_id}.requires_complete_card_program must be true"
                )));
            }
            let cond_label = format!("{handler_id}.condition");
            let condition = req_obj(map, "condition", handler_id)?;
            require_exact_keys(
                condition,
                &["affected_player_relation", "library_size"],
                &cond_label,
            )?;
            if req_str(condition, "affected_player_relation", &cond_label)? != "source_controller" {
                return Err(err(format!(
                    "{cond_label}.affected_player_relation must be `source_controller`"
                )));
            }
            if req_field(condition, "library_size", &cond_label)?.as_u64() != Some(0) {
                return Err(err(format!("{cond_label}.library_size must be 0")));
            }
            let mod_label = format!("{handler_id}.modification");
            let modification = req_obj(map, "modification", handler_id)?;
            require_exact_keys(modification, &["operation"], &mod_label)?;
            if req_str(modification, "operation", &mod_label)? != "win_instead_of_empty_draw" {
                return Err(err(format!(
                    "{mod_label}.operation must be `win_instead_of_empty_draw`"
                )));
            }
            DrawReplacementRule::WinEmptyLibrary
        }
        _ => unreachable!(),
    };

    rule.validate().map_err(|e| err(e.to_string()))?;
    Ok(Some(AbilityKind::Entry {
        rule: EntryRule::DrawReplacement { rule },
    }))
}

// ============================================================================
// Unit tests
// ============================================================================

#[cfg(test)]

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{CardProgram, CardRecord};
    use serde_json::json;
    use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef};

    fn test_reject_unrepresented(raw: &Value, label: &str) -> LoweringResult<()> {
        if let Some(kind) = raw.get("kind").and_then(Value::as_str) {
            if matches!(
                kind,
                "third_quantity"
                    | "per_player_public_query_life_loss_amount"
                    | "existing_named_counter_count"
                    | "current_turn_spell_count_life"
            ) {
                return Err(err(format!(
                    "{label} amount kind `{kind}` is not yet representable in AmountExpr"
                )));
            }
        }
        Ok(())
    }

    fn test_lower_dynamic_amount(
        ctx: &LoweringContext<'_>,
        _targets: &[TargetRequirement],
        raw: &Value,
        _label: &str,
    ) -> LoweringResult<AmountExpr> {
        np_lower_queries::quantities::lower_amount(raw, ctx.schema_version)
    }

    fn lower_draw_w9(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        super::lower_draw_w9(
            ctx,
            map,
            targets,
            derivatives,
            &|_ctx, _map, _targets| Err(err("death_combat_draw hook not configured in unit test")),
            &test_reject_unrepresented,
            &test_lower_dynamic_amount,
        )
    }

    fn lower_draw_each_player_w9(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        super::lower_draw_each_player_w9(
            ctx,
            map,
            targets,
            derivatives,
            &test_reject_unrepresented,
            &test_lower_dynamic_amount,
        )
    }

    fn lower_draw_each_player_with_groups(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        target_groups: &[TargetGroup],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        super::lower_draw_each_player_with_groups(
            ctx,
            map,
            targets,
            target_groups,
            derivatives,
            &test_reject_unrepresented,
            &test_lower_dynamic_amount,
        )
    }

    fn test_record(mana_cost: Option<&str>) -> CardRecord {
        let mut val = json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "name": "Test Card",
            "layout": "normal",
            "type_line": "Sorcery",
            "colors": ["U"],
            "color_identity": ["U"],
            "keywords": [],
            "faces": []
        });
        if let Some(mc) = mana_cost {
            val["mana_cost"] = json!(mc);
        }
        serde_json::from_value(val).expect("valid CardRecord fixture")
    }

    fn test_program() -> CardProgram {
        serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "trust_level": "trusted",
            "requires_arbiter": false,
            "faces": [],
            "abilities": [],
            "residuals": []
        }))
        .expect("valid CardProgram fixture")
    }

    fn obj(v: Value) -> Map<String, Value> {
        v.as_object().expect("json object").clone()
    }

    #[test]
    fn activated_draw_x_requires_declared_mana_symbols() {
        let rec = test_record(None);
        let prog = test_program();
        let mut ability = AbilityIR {
            event: "activate".into(),
            active_zone: "battlefield".into(),
            capability_dependencies: vec![
                "activation.mana_cost.announced_x".into(),
                "quantity_expression.declared_effect_amount".into(),
            ],
            cost_schema: Some(json!({"activation_limit": "exhaust_once", "announced_x_symbols": 1, "choices": [], "complex_symbols": [], "discard_source": false, "energy_payment": 0, "exile_source": false, "life_payment": 0, "loyalty_delta": null, "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 2, "W": 0}, "sacrifice_source": false, "source_counter_removal_cost": null, "tap_source": true, "text": "{X}{U}{U}, {T}", "uncompiled_costs": [], "untap_source": false})),
            ..AbilityIR::default()
        };
        let draw = obj(json!({
            "op": "draw", "player": "$controller", "private": true,
            "count": {"kind":"cast_x_effect_amount","schema_version":1,"coefficient":1}
        }));
        let lower = |ability: &AbilityIR, schema_version| {
            let mut ctx = LoweringContext::new(&rec, &prog, schema_version);
            ctx.current_ability = Some(ability);
            lower_draw_w9(&ctx, &draw, &[], &mut Vec::new())
        };
        let op = lower(&ability, 6).unwrap();
        assert_eq!(op, Operation::DrawAmount {
            amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
        });
        assert_eq!(serde_json::from_value::<Operation>(serde_json::to_value(&op).unwrap()).unwrap(), op);
        assert!(lower(&ability, 5).is_err());
        ability.cost_schema.as_mut().unwrap()["announced_x_symbols"] = json!(0);
        assert!(lower(&ability, 6).is_err());
        ability.cost_schema = None;
        assert!(lower(&ability, 6).is_err());
    }

    #[test]
    fn draw_fixed_dynamic_and_targeted() {
        let rec = test_record(Some("{X}{U}"));
        let prog = test_program();
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut derivs = Vec::new();

        let fixed = lower_draw_w9(
            &ctx,
            &obj(json!({"op": "draw", "player": "$controller", "count": 2, "private": true})),
            &[],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(fixed, Operation::Draw { amount: 2 });

        let dyn_x = lower_draw_w9(
            &ctx,
            &obj(json!({
                "op": "draw",
                "player": "$controller",
                "count": {"kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1},
                "private": true
            })),
            &[],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(
            dyn_x,
            Operation::DrawAmount {
                amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            }
        );

        let tgt = lower_draw_w9(
            &ctx,
            &obj(json!({"op": "draw", "player": "$target.0", "count": 2, "private": true})),
            &[TargetRequirement::Player],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(
            tgt,
            Operation::DrawFor {
                amount: 2,
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
            }
        );
    }

    #[test]
    fn draw_each_player_dynamic_x() {
        let rec = test_record(Some("{X}{U}"));
        let prog = test_program();
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut derivs = Vec::new();

        let op = lower_draw_each_player_w9(
            &ctx,
            &obj(json!({
                "op": "draw_each_player",
                "count": {"kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1}
            })),
            &[],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(
            op,
            Operation::DrawEachPlayerAmount {
                amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            }
        );
    }

    #[test]
    fn draw_each_player_w7_widening_and_targeted_dynamic_gap() {
        let rec = test_record(Some("{X}{2}{U}"));
        let prog = test_program();
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut derivs = Vec::new();

        // Both Player and OpponentPlayer, plus reversed order and optional private: true.
        let both_player = lower_draw_each_player_w9(
            &ctx,
            &obj(json!({
                "op": "draw_each_player",
                "players": ["$controller", "$target.0"],
                "count": 2,
                "private": true
            })),
            &[TargetRequirement::Player],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(
            both_player,
            Operation::Sequence {
                body: vec![
                    Operation::Draw { amount: 2 },
                    Operation::DrawFor {
                        amount: 2,
                        recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                    },
                ],
            }
        );

        let reversed = lower_draw_each_player_w9(
            &ctx,
            &obj(json!({
                "op": "draw_each_player",
                "players": ["$target.0", "$controller"],
                "count": 1
            })),
            &[TargetRequirement::OpponentPlayer],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(
            reversed,
            Operation::Sequence {
                body: vec![
                    Operation::DrawFor {
                        amount: 1,
                        recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                    },
                    Operation::Draw { amount: 1 },
                ],
            }
        );

        let single_tgt = lower_draw_each_player_w9(
            &ctx,
            &obj(json!({
                "op": "draw_each_player",
                "players": ["$target.0"],
                "count": 3
            })),
            &[TargetRequirement::Player],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(
            single_tgt,
            Operation::DrawFor {
                amount: 3,
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
            }
        );

        let dyn_tgt_err = lower_draw_w9(
            &ctx,
            &obj(json!({
                "op": "draw",
                "player": "$target.0",
                "count": {"kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1},
                "private": true
            })),
            &[TargetRequirement::Player],
            &mut derivs,
        )
        .unwrap_err()
        .message;
        assert!(dyn_tgt_err.contains("DrawForAmount"));
    }

    #[test]
    fn draw_each_player_w7q_siblings_and_remaining_all_active_reject() {
        let rec = test_record(Some("{2}{B}"));
        let prog = test_program();
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut derivs = Vec::new();

        // Accept: Otherworld Atlas (source_characteristic charge counter count)
        let atlas = lower_draw_each_player_w9(
            &ctx,
            &obj(json!({
                "op": "draw_each_player",
                "count": {
                    "binding_id": null,
                    "characteristic": null,
                    "coefficient": 1,
                    "counter_name": "charge",
                    "history_fact": null,
                    "kind": "scalar_effect_amount",
                    "origin": "source_characteristic",
                    "schema_version": 2
                }
            })),
            &[],
            &mut derivs,
        )
        .unwrap();
        assert!(matches!(
            atlas,
            Operation::DrawEachPlayerAmount {
                amount: AmountExpr::PublicQuery { .. } | AmountExpr::SourceStat { .. },
            }
        ));

        // Accept: Master of the Feast / Words of Wisdom (scope: controller_opponents)
        let opp_op = lower_draw_each_player_w9(
            &ctx,
            &obj(json!({
                "op": "draw_each_player",
                "scope": "controller_opponents",
                "count": 1
            })),
            &[],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(
            opp_op,
            Operation::DrawFor {
                amount: 1,
                recipient: RecipientRef::Opponents,
            }
        );

        // Accept: Clockwork Fox (scope: controller_and_opponents, controller_count: 2)
        let fox_op = lower_draw_each_player_w9(
            &ctx,
            &obj(json!({
                "op": "draw_each_player",
                "scope": "controller_and_opponents",
                "controller_count": 2,
                "count": 1
            })),
            &[],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(
            fox_op,
            Operation::DrawControllerAndOpponents {
                controller_amount: 2,
                opponent_amount: 1,
            }
        );

        // Accept: Bonder's Ornament (controls_permanent_named)
        let ornament_op = lower_draw_each_player_w9(
            &ctx,
            &obj(json!({
                "op": "draw_each_player",
                "count": 1,
                "controls_permanent_named": "Bonder's Ornament"
            })),
            &[],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(
            ornament_op,
            Operation::DrawFor {
                amount: 1,
                recipient: RecipientRef::BattlefieldControllers {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        literal_name: Some("Bonder's Ornament".to_string()),
                        ..ObjectPredicate::default()
                    },
                },
            }
        );

        // Accept: Shatter the Sky (creature_control_draw_query power >= 4)
        let shatter_op = lower_draw_each_player_w9(
            &ctx,
            &obj(json!({
                "op": "draw_each_player",
                "count": 1,
                "private": true,
                "creature_control_draw_query": {
                    "types_all": ["creature"],
                    "zones": ["battlefield"],
                    "numeric_characteristic": {"characteristic": "power", "comparison": "at_least", "value": 4}
                }
            })),
            &[],
            &mut derivs,
        )
        .unwrap();
        assert!(matches!(
            shatter_op,
            Operation::DrawFor {
                amount: 1,
                recipient: RecipientRef::BattlefieldControllers { .. },
            }
        ));

        // Accept: Huddle Up / Gleaming Splendor ($target_group.target_0) & Jace ($targets)
        let player_group = np_card_program::artifacts::action_targets::TargetGroup::new(
            np_card_program::artifacts::action_targets::TargetGroupId(0),
            TargetRequirement::Player,
            np_card_program::artifacts::action_targets::TargetCount::Fixed(2),
        );
        let grp_op = lower_draw_each_player_with_groups(
            &ctx,
            &obj(json!({
                "op": "draw_each_player",
                "players": "$target_group.target_0",
                "count": 1
            })),
            &[],
            &[player_group.clone()],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(
            grp_op,
            Operation::DrawFor {
                amount: 1,
                recipient: RecipientRef::AnnouncedPlayerSet { group: 0 },
            }
        );

        let mut other_group = player_group.clone();
        other_group.id.0 = 1;
        let ambiguous = lower_draw_each_player_with_groups(
            &ctx,
            &obj(json!({"op": "draw_each_player", "players": "$targets", "count": 1})),
            &[],
            &[player_group.clone(), other_group],
            &mut derivs,
        )
        .unwrap_err();
        assert!(ambiguous.message.contains("exactly one target group"));

        let jace_op = lower_draw_each_player_with_groups(
            &ctx,
            &obj(json!({
                "op": "draw_each_player",
                "players": "$targets",
                "count": 20
            })),
            &[],
            &[player_group],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(
            jace_op,
            Operation::DrawFor {
                amount: 20,
                recipient: RecipientRef::AnnouncedPlayerSet { group: 0 },
            }
        );

        // Reject: untargeted/missing-group $target_group.target_0 and $targets
        let grp_err = lower_draw_each_player_w9(
            &ctx,
            &obj(json!({
                "op": "draw_each_player",
                "players": "$target_group.target_0",
                "count": 1
            })),
            &[],
            &mut derivs,
        )
        .unwrap_err()
        .message;
        assert!(grp_err.contains("AnnouncedPlayerSet"));
        let targets_err = lower_draw_each_player_w9(
            &ctx,
            &obj(json!({
                "op": "draw_each_player",
                "count": 20,
                "players": "$targets"
            })),
            &[],
            &mut derivs,
        )
        .unwrap_err()
        .message;
        assert!(targets_err.contains("$targets"));

        let mut qualified = obj(json!({
            "op": "draw_each_player", "count": 1, "private": true,
            "creature_control_draw_query": {
                "zones": ["battlefield"], "types_all": ["creature"], "minimum_color_count": 2
            }
        }));
        assert!(matches!(
            lower_draw_each_player_w9(&ctx, &qualified, &[], &mut derivs).unwrap(),
            Operation::DrawFor {
                amount: 1,
                recipient: RecipientRef::BattlefieldControllers { predicate },
            } if predicate.minimum_color_count == Some(2)
        ));
        for query in [
            json!({"zones": ["battlefield"], "types_all": ["creature"]}),
            json!({"zones": ["battlefield"], "types_all": ["artifact"], "minimum_color_count": 2}),
            json!({"zones": ["battlefield"], "types_all": ["creature"], "minimum_color_count": 1}),
        ] {
            qualified.insert("creature_control_draw_query".into(), query);
            assert!(lower_draw_each_player_w9(&ctx, &qualified, &[], &mut derivs).is_err());
        }

        // Reject: invalid/empty creature_control_draw_query
        assert!(
            lower_draw_each_player_w9(
                &ctx,
                &obj(json!({
                    "op": "draw_each_player",
                    "count": 1,
                    "private": true,
                    "creature_control_draw_query": {}
                })),
                &[],
                &mut derivs,
            )
            .is_err()
        );
    }

    #[test]
    fn dredge_and_draw_result_replacement_gap_handlers() {
        let rec = test_record(Some("{1}{B}"));
        let prog = test_program();
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut derivs = Vec::new();

        let dredge_err = lower_dredge_gap(
            &ctx,
            &obj(json!({"op": "dredge", "amount": 3})),
            &[],
            &mut derivs,
        )
        .unwrap_err()
        .message;
        assert!(dredge_err.contains("dredge"));
        assert!(dredge_err.contains("DrawReplacementRule::Dredge"));
        assert!(dredge_err.contains("amount=3"));
        assert!(dredge_err.contains("replacement.draw.dredge.v1"));
        assert!(!dredge_err.contains("no draw-replacement variant"));

        let mult_err = lower_draw_result_replacement_gap(
            &ctx,
            &obj(json!({"op": "draw_replacement", "kind": "multiply"})),
            &[],
            &mut derivs,
        )
        .unwrap_err()
        .message;
        assert!(mult_err.contains("draw_replacement"));
        assert!(mult_err.contains("multiply"));
        assert!(mult_err.contains("DrawReplacementRule::MultiplyDraws"));
        assert!(mult_err.contains("replacement.draw.result.*"));
        assert!(!mult_err.contains("no draw-result multiply/win variant"));

        let win_err = lower_draw_result_replacement_gap(
            &ctx,
            &obj(json!({"op": "draw_replacement", "kind": "empty_library_win"})),
            &[],
            &mut derivs,
        )
        .unwrap_err()
        .message;
        assert!(win_err.contains("empty_library_win"));
        assert!(win_err.contains("WinEmptyLibrary"));
        assert!(!win_err.contains("no draw-result multiply/win variant"));
    }

    #[test]
    fn death_draw_binds_age_to_original_self_death_only() {
        let record = test_record(None);
        let program = test_program();
        let effect = json!({"op":"draw","player":"$controller","private":true,
            "count":{"binding_id":null,"characteristic":null,"coefficient":1,
                "counter_name":"age","history_fact":null,"kind":"scalar_effect_amount",
                "origin":"source_characteristic","schema_version":2}});
        let mut ability = AbilityIR {
            active_zone: "battlefield".into(), event: "creature.dies.self".into(),
            effects: vec![effect.clone()],
            capability_dependencies: [
                "trigger.event.normalized_zone_change", "zone.draw.library_to_hand",
                "quantity_expression.scalar_effect_amount",
            ].into_iter().map(str::to_owned).collect(),
            ..AbilityIR::default()
        };
        let lower = |ability: &AbilityIR| {
            let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
            ctx.current_ability = Some(ability);
            lower_draw_w9(&ctx, effect.as_object().unwrap(), &[], &mut Vec::new())
        };
        assert_eq!(lower(&ability).unwrap(), Operation::DrawForSourceDeathCounter {
            counter: np_card_program::artifacts::CounterKind::Age,
        });
        ability.event = "creature.dies".into();
        assert!(!matches!(lower(&ability), Ok(Operation::DrawForSourceDeathCounter { .. })));
        ability.event = "creature.dies.self".into();
        ability.effects[0]["count"]["counter_name"] = json!("charge");
        assert!(lower(&ability).is_err());
    }

    #[test]
    fn death_draw_counters_are_named_and_paired_loss_shares_the_receipt() {
        let record = test_record(None);
        let program = test_program();
        let mut draw = json!({"op":"draw","player":"$controller","private":true,
            "count":{"binding_id":null,"characteristic":null,"coefficient":1,
                "counter_name":"+1/+1","history_fact":null,"kind":"scalar_effect_amount",
                "origin":"source_characteristic","schema_version":2}});
        let mut ability = AbilityIR {
            active_zone: "battlefield".into(), event: "creature.dies.self".into(),
            effects: vec![draw.clone()],
            capability_dependencies: [
                "trigger.event.normalized_zone_change", "zone.draw.library_to_hand",
                "quantity_expression.scalar_effect_amount", "life.change.effect",
                "resolution.effect_sequence.fixed_controller",
            ].into_iter().map(str::to_owned).collect(),
            ..AbilityIR::default()
        };
        let lower = |ability: &AbilityIR, index: usize| {
            let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(index);
            ctx.current_ability = Some(ability);
            let map = ability.effects[index].as_object().unwrap();
            match index {
                0 => lower_draw_w9(&ctx, map, &[], &mut Vec::new()),
                _ => lower_paired_death_counter_loss(&ctx, map, &[]),
            }
        };
        for (name, counter) in [
            ("+1/+1", CounterKind::PlusOnePlusOne), ("-1/-1", CounterKind::MinusOneMinusOne),
            ("oil", CounterKind::Oil), ("age", CounterKind::Age),
        ] {
            ability.effects[0]["count"]["counter_name"] = json!(name);
            assert_eq!(lower(&ability, 0).unwrap(), Operation::DrawForSourceDeathCounter { counter });
        }
        draw["count"]["binding_id"] = json!("front:shared:x");
        let loss = json!({"op":"lose_life","player":"$controller","amount":draw["count"]});
        ability.effects = vec![draw.clone(), loss.clone()];
        assert_eq!(lower(&ability, 0).unwrap(), Operation::DrawForSourceDeathCounter {
            counter: CounterKind::PlusOnePlusOne,
        });
        assert_eq!(lower(&ability, 1).unwrap(), Operation::LoseLifeForSourceDeathCounter {
            counter: CounterKind::PlusOnePlusOne,
        });
        for (field, value) in [
            ("binding_id", json!("front:different:x")), ("coefficient", json!(2)),
            ("counter_name", json!("oil")),
        ] {
            ability.effects[1]["amount"][field] = value;
            assert!(lower(&ability, 0).is_err());
            assert!(lower(&ability, 1).is_err());
            ability.effects[1] = loss.clone();
        }
        ability.effects.pop();
        assert!(lower(&ability, 0).is_err());
    }

    #[test]
    fn upkeep_refill_keeps_the_guard_and_resolving_hand_difference_in_sync() {
        use np_card_program::artifacts::quantity::AmountExpr;

        let record = test_record(None);
        let program = test_program();
        let draw = json!({
            "op":"draw","player":"$controller",
            "controller_upkeep_hand_refill":{"limit":7,"schema_version":1}
        });
        let mut ability = AbilityIR {
            active_zone: "battlefield".into(),
            event: "step.begin".into(),
            event_condition: Some(json!({"all":[
                {"all":[
                    {"field":"player","op":"eq","value":"$source.controller"},
                    {"field":"step","op":"eq","value":"upkeep"}
                ]},
                {"field":"fixed_public_state_condition","op":"truthy","value":true,
                    "condition":{"kind":"controller_hand_count_at_most","amount":6,
                        "counter_name":null,"schema_version":1}}
            ]})),
            effects: vec![draw.clone()],
            capability_dependencies: vec![
                "zone.draw.library_to_hand".into(),
                "trigger.condition.controller_upkeep_hand_refill".into(),
                "trigger.condition.fixed_public_state".into(),
            ],
            ..AbilityIR::default()
        };
        let lower = |ability: &AbilityIR| {
            let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
            ctx.current_ability = Some(ability);
            lower_draw_w9(&ctx, draw.as_object().unwrap(), &[], &mut Vec::new())
        };
        let Operation::DrawAmount { amount: AmountExpr::Adjusted { arithmetic, .. } } =
            lower(&ability).unwrap()
        else {
            panic!("expected a live difference");
        };
        assert_eq!(arithmetic.apply(2).unwrap(), 5);
        assert_eq!(arithmetic.apply(6).unwrap(), 1);
        ability.event_condition.as_mut().unwrap()["all"][1]["condition"]["amount"] = json!(7);
        assert!(lower(&ability).is_err());
    }

    #[test]
    fn end_step_refill_binds_exact_live_hand_deficit() {
        use np_card_program::artifacts::quantity::AmountExpr;
        let record = test_record(None);
        let program = test_program();
        for limit in [8, 10] {
            let draw = json!({
                "op":"draw","player":"$controller",
                "controller_end_step_hand_refill":{"limit":limit,"schema_version":1}
            });
            let mut ability = AbilityIR {
                active_zone: "battlefield".into(),
                event: "step.begin".into(),
                event_condition: Some(json!({"all":[
                    {"all":[
                        {"field":"player","op":"eq","value":"$source.controller"},
                        {"field":"step","op":"eq","value":"end_step"}
                    ]},
                    {"field":"fixed_public_state_condition","op":"truthy","value":true,
                        "condition":{"kind":"controller_hand_count_at_most","amount":limit-1,
                            "counter_name":null,"schema_version":1}}
                ]})),
                effects: vec![draw.clone()],
                capability_dependencies: vec![
                    "zone.draw.library_to_hand".into(),
                    "trigger.condition.controller_end_step_hand_refill".into(),
                    "trigger.condition.fixed_public_state".into(),
                ],
                ..AbilityIR::default()
            };
            let lower = |ability: &AbilityIR| {
                let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
                ctx.current_ability = Some(ability);
                lower_draw_w9(&ctx, draw.as_object().unwrap(), &[], &mut Vec::new())
            };
            let Operation::DrawAmount { amount: AmountExpr::Adjusted { arithmetic, .. } } =
                lower(&ability).unwrap()
            else { panic!("expected a live hand deficit"); };
            assert_eq!(arithmetic.apply(2).unwrap(), limit-2);
            assert_eq!(arithmetic.apply(limit-1).unwrap(), 1);
            ability.event_condition.as_mut().unwrap()["all"][1]["condition"]["amount"] = json!(limit);
            assert!(lower(&ability).is_err());
            ability.event_condition.as_mut().unwrap()["all"][1]["condition"]["amount"] = json!(limit-1);
            ability.event_condition.as_mut().unwrap()["all"][0]["all"][1]["value"] = json!("upkeep");
            assert!(lower(&ability).is_err());
        }
    }

    #[test]
    fn off_turn_cast_draw_binds_caster_and_rejects_wrong_roles() {
        let record = test_record(None);
        let program = test_program();
        let draw = json!({
            "op":"draw", "player":"$context.controller", "count":1,
            "private":true, "draw_off_turn_cast_controller":1
        });
        let mut ability = AbilityIR {
            active_zone: "battlefield".into(),
            event: "spell.cast".into(),
            event_condition: Some(json!({"field":"controller","op":"ne","value":"$active_player"})),
            effects: vec![draw.clone()],
            capability_dependencies: vec![
                "zone.draw.library_to_hand".into(),
                "resolution.event_player.fixed_result".into(),
            ],
            ..AbilityIR::default()
        };
        let lower = |ability: &AbilityIR, descriptor: &Value, targets: &[TargetRequirement]| {
            let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
            ctx.current_ability = Some(ability);
            lower_draw_w9(&ctx, descriptor.as_object().unwrap(), targets, &mut Vec::new())
        };
        assert_eq!(
            lower(&ability, &draw, &[]).unwrap(),
            Operation::DrawFor { amount: 1, recipient: RecipientRef::ContextPlayer }
        );
        assert!(lower(&ability, &draw, &[TargetRequirement::Player]).is_err());
        for (field, value) in [
            ("player", json!("$controller")),
            ("draw_off_turn_cast_controller", json!(2)),
            ("private", json!(false)),
        ] {
            let mut invalid = draw.clone();
            invalid[field] = value;
            ability.effects[0] = invalid.clone();
            assert!(lower(&ability, &invalid, &[]).is_err());
        }
        ability.effects[0] = draw.clone();
        ability.event_condition.as_mut().unwrap()["op"] = json!("eq");
        assert!(lower(&ability, &draw, &[]).is_err());
    }

    #[test]
    fn noncombat_damage_draw_requires_exact_dealt_amount_and_opponent() {
        use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef};

        let record = test_record(None);
        let program = test_program();
        let draw = json!({
            "committed_noncombat_opponent_draw_version":1,
            "count":{
                "binding_id":null, "characteristic":null, "coefficient":1,
                "history_fact":null, "kind":"scalar_effect_amount",
                "origin":"committed_event_amount", "schema_version":1
            },
            "op":"draw", "player":"$controller", "private":true
        });
        let mut ability = AbilityIR {
            active_zone: "battlefield".into(),
            event: "damage.dealt".into(),
            event_condition: Some(json!({"all":[
                {"field":"source_controller","op":"eq","value":"$source.controller"},
                {"field":"target_kind","op":"eq","value":"player"},
                {"field":"target","op":"ne","value":"$source.controller"},
                {"field":"combat","op":"eq","value":false}
            ]})),
            effects: vec![draw.clone()],
            capability_dependencies: vec![
                "zone.draw.library_to_hand".into(),
                "quantity_expression.scalar_effect_amount".into(),
                "trigger.result.controlled_noncombat_damage_private_draw".into(),
            ],
            ..AbilityIR::default()
        };
        let lower = |ability: &AbilityIR, descriptor: &Value| {
            let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
            ctx.current_ability = Some(ability);
            lower_draw_w9(&ctx, descriptor.as_object().unwrap(), &[], &mut Vec::new())
        };
        assert_eq!(
            lower(&ability, &draw).unwrap(),
            Operation::DrawAmount { amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount) }
        );
        let mut invalid = draw.clone();
        invalid["count"]["coefficient"] = json!(2);
        ability.effects[0] = invalid.clone();
        assert!(lower(&ability, &invalid).is_err());
        ability.effects[0] = draw.clone();
        ability.event_condition.as_mut().unwrap()["all"][2]["op"] = json!("eq");
        assert!(lower(&ability, &draw).is_err());
    }

    #[test]
    fn draw_private_key_optional_in_v6_and_required_pre_v6() {
        let rec = test_record(Some("{U}"));
        let prog = test_program();
        let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
        let mut derivs = Vec::new();

        // v6 omitting `private` lowers normally
        let op = lower_draw_w9(
            &ctx_v6,
            &obj(json!({"op": "draw", "player": "$controller", "count": 1})),
            &[],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(op, Operation::Draw { amount: 1 });

        // v6 with `private: false` or non-boolean fails closed
        let false_err = lower_draw_w9(
            &ctx_v6,
            &obj(json!({"op": "draw", "player": "$controller", "count": 1, "private": false})),
            &[],
            &mut derivs,
        )
        .unwrap_err()
        .message;
        assert!(false_err.contains("private: true"));

        let bad_type_err = lower_draw_w9(
            &ctx_v6,
            &obj(json!({"op": "draw", "player": "$controller", "count": 1, "private": "yes"})),
            &[],
            &mut derivs,
        )
        .unwrap_err()
        .message;
        assert!(bad_type_err.contains("must be a boolean"));

        // v6 omitting `private` still rejects unknown keys
        assert!(
            lower_draw_w9(
                &ctx_v6,
                &obj(json!({"op": "draw", "player": "$controller", "count": 1, "extra": true})),
                &[],
                &mut derivs,
            )
            .is_err()
        );

        // pre-v6 omitting `private` still fails closed
        let v5_err = lower_draw_w9(
            &ctx_v5,
            &obj(json!({"op": "draw", "player": "$controller", "count": 1})),
            &[],
            &mut derivs,
        )
        .unwrap_err()
        .message;
        assert!(v5_err.contains("private: true"));
    }

    #[test]
    fn draw_limit_requires_its_exact_static_player_relation() {
        let record = test_record(None);
        let mut program = test_program();
        program.abilities.push(AbilityIR {
            event: "draw.permission".into(),
            active_zone: "battlefield".into(),
            capability_dependencies: vec!["zone.draw.library_to_hand".into()],
            ..AbilityIR::default()
        });
        program.abilities[0].handlers = vec![serde_json::json!({
            "condition":{"affected_player_relation":"opponent"},
            "event":"draw.permission","handler_id":"restriction.draw.maximum-per-turn.v1",
            "restriction":{"maximum_per_turn":1},"schema_version":1
        })];
        let lower = |program: &np_lowering_input::input::CardProgram| {
            lower_draw_limit(&LoweringContext::new(&record, program, 6), &program.abilities[0])
        };
        assert!(matches!(lower(&program).unwrap(), AbilityKind::Entry {
            rule: EntryRule::DrawLimit { opponents_only:true },
        }));
        program.abilities[0].handlers[0]["condition"]["affected_player_relation"] = serde_json::json!("any");
        assert!(matches!(lower(&program).unwrap(), AbilityKind::Entry {
            rule: EntryRule::DrawLimit { opponents_only:false },
        }));
        program.abilities[0].handlers[0]["restriction"]["maximum_per_turn"] = serde_json::json!(2);
        assert!(lower(&program).is_err());
    }

    #[test]
    fn try_lower_draw_replacement_all_four_handlers_and_rejections() {
        let rec = test_record(Some("{2}{U}"));
        let prog = test_program();
        let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v5 = LoweringContext::new(&rec, &prog, 5);

        let make = |active_zone: &str, event: &str, handler: Value| AbilityIR {
            active_zone: active_zone.to_string(),
            event: event.to_string(),
            handlers: vec![handler],
            ..AbilityIR::default()
        };

        let mut exile = make("battlefield", "draw", json!({
            "handler_id":"replacement.draw.result.exile_top_turn_play.v1",
            "event":"draw","schema_version":1,
            "condition":{"affected_player_relation":"source_controller"},
            "modification":{"operation":"exile_top_for_turn_play"}
        }));
        exile.capability_dependencies.push("zone.draw.replacement.exile_top_turn_play".into());
        assert!(matches!(try_lower_draw_replacement(&ctx_v6, &exile).unwrap(),
            Some(AbilityKind::Entry { rule: EntryRule::DrawReplacement {
                rule: DrawReplacementRule::ExileTopTwoForTurnPlay
            }})));
        assert!(try_lower_draw_replacement(&ctx_v5, &exile).is_err());
        exile.handlers[0]["condition"]["affected_player_relation"] = json!("opponent");
        assert!(try_lower_draw_replacement(&ctx_v6, &exile).is_err());
        exile.handlers[0]["condition"]["affected_player_relation"] = json!("source_controller");
        exile.handlers[0]["modification"]["count"] = json!(3);
        assert!(try_lower_draw_replacement(&ctx_v6, &exile).is_err());

        // 1. Dredge (Dakmor Salvage)
        let dredge_ab = make(
            "graveyard",
            "draw",
            json!({
                "event": "draw",
                "handler_id": "replacement.draw.dredge.v1",
                "modification": { "mill_count": 2 },
                "schema_version": 1
            }),
        );
        assert_eq!(
            try_lower_draw_replacement(&ctx_v6, &dredge_ab).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::DrawReplacement {
                    rule: DrawReplacementRule::Dredge { mill_count: 2 },
                },
            })
        );

        // 2. Multiply (Thought Reflection / Mr. Spock)
        let multiply_ab = make(
            "battlefield",
            "draw",
            json!({
                "condition": { "affected_player_relation": "source_controller" },
                "event": "draw",
                "handler_id": "replacement.draw.result.multiply.v1",
                "modification": { "factor": 2 },
                "schema_version": 1
            }),
        );
        assert_eq!(
            try_lower_draw_replacement(&ctx_v6, &multiply_ab).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::DrawReplacement {
                    rule: DrawReplacementRule::MultiplyDraws {
                        factor: 2,
                        after_first_in_own_draw_step: false,
                    },
                },
            })
        );

        // 3. Multiply after first (Teferi's Ageless Insight)
        let after_first_ab = make(
            "battlefield",
            "draw",
            json!({
                "condition": { "affected_player_relation": "source_controller" },
                "event": "draw",
                "handler_id": "replacement.draw.result.multiply_after_first.v1",
                "modification": { "factor": 2 },
                "schema_version": 1
            }),
        );
        assert_eq!(
            try_lower_draw_replacement(&ctx_v6, &after_first_ab).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::DrawReplacement {
                    rule: DrawReplacementRule::MultiplyDraws {
                        factor: 2,
                        after_first_in_own_draw_step: true,
                    },
                },
            })
        );

        // 4. Win empty library (Laboratory Maniac)
        let win_ab = make(
            "battlefield",
            "draw",
            json!({
                "condition": {
                    "affected_player_relation": "source_controller",
                    "library_size": 0
                },
                "event": "draw",
                "handler_id": "replacement.draw.result.win_empty_library.v1",
                "modification": { "operation": "win_instead_of_empty_draw" },
                "requires_complete_card_program": true,
                "schema_version": 1
            }),
        );
        assert_eq!(
            try_lower_draw_replacement(&ctx_v6, &win_ab).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::DrawReplacement {
                    rule: DrawReplacementRule::WinEmptyLibrary,
                },
            })
        );

        // Pre-v6 rejection for all 4 handlers
        for ab in [&dredge_ab, &multiply_ab, &after_first_ab, &win_ab] {
            assert!(
                try_lower_draw_replacement(&ctx_v5, ab)
                    .unwrap_err()
                    .message
                    .contains("schema version 6+")
            );
        }

        // Unknown-field rejection
        let extra_handler_field = make(
            "graveyard",
            "draw",
            json!({
                "event": "draw",
                "handler_id": "replacement.draw.dredge.v1",
                "modification": { "mill_count": 2 },
                "schema_version": 1,
                "unexpected": true
            }),
        );
        assert!(try_lower_draw_replacement(&ctx_v6, &extra_handler_field).is_err());

        let extra_mod_field = make(
            "battlefield",
            "draw",
            json!({
                "condition": { "affected_player_relation": "source_controller" },
                "event": "draw",
                "handler_id": "replacement.draw.result.multiply.v1",
                "modification": { "factor": 2, "extra": 1 },
                "schema_version": 1
            }),
        );
        assert!(try_lower_draw_replacement(&ctx_v6, &extra_mod_field).is_err());

        let extra_cond_field = make(
            "battlefield",
            "draw",
            json!({
                "condition": {
                    "affected_player_relation": "source_controller",
                    "library_size": 0,
                    "extra": "nope"
                },
                "event": "draw",
                "handler_id": "replacement.draw.result.win_empty_library.v1",
                "modification": { "operation": "win_instead_of_empty_draw" },
                "requires_complete_card_program": true,
                "schema_version": 1
            }),
        );
        assert!(try_lower_draw_replacement(&ctx_v6, &extra_cond_field).is_err());

        // Non-matching handler returns Ok(None)
        let other_ab = make(
            "battlefield",
            "draw",
            json!({ "handler_id": "replacement.zone.entry-state.v1" }),
        );
        assert_eq!(try_lower_draw_replacement(&ctx_v6, &other_ab).unwrap(), None);
    }
}
