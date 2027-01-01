//! Exact producer frames for committed player-hit consequences.
use crate::lowering::context::LoweringContext;
use crate::lowering::input::AbilityIR;
use _np_rules_native::game::artifacts::{AbilityKind, DamageDealtFilter, TriggerEvent};
use serde_json::{Value, json};

fn frame(ctx: &LoweringContext<'_>, ability: &AbilityIR, event: &str, caps: &[&str]) -> bool {
    ctx.schema_version >= 6
        && ability.active_zone == "battlefield"
        && ability.event == event
        && ability.target_schema.is_none()
        && ability.cost_schema.is_none()
        && ability.trigger_limit.is_none()
        && ability.modes.is_empty()
        && ability.handlers.is_empty()
        && !ability.has_coverage("one_or_more_event_batch")
        && caps.iter().all(|cap| ability.has_capability(cap))
}

pub(crate) fn return_permanent_dealer(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> bool {
    frame(
        ctx,
        ability,
        "damage.dealt",
        &[
            "permanent.return.owner_hand",
            "resolution.event_object.fixed_result",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_damage",
        ],
    ) && ability.event_condition
        == Some(json!({"all":[
            {"field":"target_kind","op":"eq","value":"player"},
            {"field":"target","op":"eq","value":"$source.controller"},
            {"field":"source_zone","op":"eq","value":"battlefield"}
        ]}))
        && ability.effects == [json!({"op":"bounce","card":"$event.permanent_object"})]
}

pub(crate) fn commander_repeat_damage(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> bool {
    frame(
        ctx,
        ability,
        "damage.dealt",
        &[
            "damage.amount.positive",
            "damage.result.commander_combat_other_opponents",
            "damage.result.player_life",
            "damage.source.event_object_current_or_lki",
            "damage.source.stack_current_or_lki",
            "quantity_expression.scalar_effect_amount",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_damage",
            "trigger.placement.apnap",
        ],
    ) && ability.event_condition
        == Some(json!({"all":[
            {"field":"source_controller","op":"eq","value":"$source.controller"},
            {"field":"source_is_commander","op":"eq","value":true},
            {"field":"source_zone","op":"eq","value":"battlefield"},
            {"field":"combat","op":"eq","value":true},
            {"field":"target_kind","op":"eq","value":"player"},
            {"field":"target","op":"ne","value":"$source.controller"},
        ]}))
        && ability.effects
            == [json!({"op":"damage_each_opponent",
                "amount":{"binding_id":null,"characteristic":null,"coefficient":1,"history_fact":null,
                    "kind":"scalar_effect_amount","origin":"committed_event_amount","schema_version":1},
                "exclude_original_damaged_player":true,
                "source":{"event":"damage.dealt","kind":"event_damage_source","schema_version":1},
            })]
}

pub(crate) fn gain_hit_players_artifacts(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> bool {
    frame(
        ctx,
        ability,
        "damage.dealt.self",
        &[
            "continuous.control.fixed_resolution",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_damage",
        ],
    ) && ability.event_condition
        == Some(json!({"all":[
            {"field":"target_kind","op":"eq","value":"player"},
            {"field":"combat","op":"truthy","value":true},
            {"field":"source_logical_object_id","op":"eq","value":"$source.logical_object_id"}
        ]}))
        && ability.effects
            == [json!({"damaged_player_artifact_control_version":1,
            "op":"gain_control_set","player":"$context.target","source":"$source"})]
}

pub(crate) fn receiving_combat_life(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> bool {
    frame(
        ctx,
        ability,
        "combat.damage.received",
        &[
            "life.change.effect",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_damage",
            "trigger.event.normalized_received_damage",
            "trigger.placement.apnap",
        ],
    ) && ability.event_condition
        == Some(json!({"all":[
            {"field":"target","op":"eq","value":"$source.ref"},
            {"field":"combat","op":"eq","value":true},
        ]}))
        && ability.effects
            == [
                json!({"combat_receiving_life_phase":"controller_gain","op":"life","schema_version":1}),
                json!({"combat_receiving_life_phase":"attacker_loss","op":"lose_life","schema_version":1}),
            ]
}

pub(crate) fn lower_receiving_combat_life(
    ctx: &LoweringContext<'_>,
    map: &serde_json::Map<String, Value>,
    targets: &[_np_rules_native::game::artifacts::TargetRequirement],
    controller_gains: bool,
) -> crate::lowering::context::LoweringResult<_np_rules_native::game::artifacts::Operation> {
    use crate::lowering::context::err;
    let index = if controller_gains { 0 } else { 1 };
    if targets.is_empty()
        && ctx.instruction_child_depth == 0
        && ctx.current_mode.is_none()
        && ctx.current_instruction_index == Some(index)
        && ctx.current_ability.is_some_and(|ability| {
            receiving_combat_life(ctx, ability) && ability.effects[index].as_object() == Some(map)
        })
    {
        Ok(_np_rules_native::game::artifacts::Operation::ReceivedCombatLife { controller_gains })
    } else {
        Err(err(
            "received combat life requires its exact grouped damage source and ordered clauses",
        ))
    }
}

pub(crate) fn combat_lands_body(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> bool {
    if ctx.schema_version < 6
        || ability.event != "damage.dealt"
        || ability.active_zone != "battlefield"
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.trigger_limit.is_some()
        || !ability.handlers.is_empty()
        || !ability.modes.is_empty()
        || !ability.has_coverage("one_or_more_event_batch")
        || ![
            "permanent.tap_state.fixed_set",
            "resolution.effect_sequence.fixed_clauses",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_damage",
            "trigger.placement.apnap",
        ]
        .into_iter()
        .all(|cap| ability.has_capability(cap))
        || ability.event_condition
            != Some(json!({"all":[
                {"field":"source_controller","op":"eq","value":"$source.controller"},
                {"field":"source_types","op":"contains_any","value":["creature"]},
                {"field":"target_kind","op":"eq","value":"player"},
                {"field":"combat","op":"truthy","value":true}
            ]}))
    {
        return false;
    }
    let lands = json!({
        "colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],
        "include_phased_out":false,"keywords_all":[],"known_to_actor":null,"owner":null,
        "subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,"types_all":["land"],
        "types_any":[],"zones":["battlefield"]
    });
    ability.effects
        == [
            json!({"combat_player_land_tap_version":1,"op":"set_public_tap_state","source":"$source","tapped":true,
           "set":{"controller_relation":"target_player","exclude_source":false,"query":lands,"target_controller":"$context.target"}}),
            json!({"op":"set_public_tap_state","source":"$source","tapped":false,
           "set":{"controller_relation":"actor","exclude_source":false,"query":lands,"target_controller":null}}),
        ]
}

pub(crate) fn lower_player_hit_result(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> Option<AbilityKind> {
    if combat_lands_body(ctx, ability) {
        use _np_rules_native::game::events::{Cardinality, SourceRoster, Subscription, Timing};
        return Some(AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                cardinality: Cardinality::OneOrMore,
                timing: Timing::ControlledCombatDamageToPlayer {
                    excluded_subtype: None,
                    required_subtype: None,
                },
                limit: None,
                intervening: None,
            }),
        });
    }
    if receiving_combat_life(ctx, ability) {
        use _np_rules_native::game::events::{Cardinality, SourceRoster, Subscription, Timing};
        return Some(AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                cardinality: Cardinality::OneOrMore,
                timing: Timing::SourceReceivesCombatDamage,
                limit: None,
                intervening: None,
            }),
        });
    }
    let filter = if return_permanent_dealer(ctx, ability) {
        DamageDealtFilter::permanent_damage_to_controller()
    } else if gain_hit_players_artifacts(ctx, ability) {
        DamageDealtFilter::self_combat_damage_to_player()
    } else if commander_repeat_damage(ctx, ability) {
        DamageDealtFilter::controlled_commander_hits_opponent()
    } else {
        return None;
    };
    Some(AbilityKind::Triggered {
        event: TriggerEvent::DamageDealtFiltered {
            filter,
            batch: false,
            limit: None,
            intervening: None,
        },
    })
}

fn exact_root(ctx: &LoweringContext<'_>, effect: &serde_json::Map<String, Value>) -> Option<()> {
    let ability = ctx.current_ability?;
    (ctx.current_instruction_index == Some(0)
        && ctx.instruction_child_depth == 0
        && ctx.current_mode.is_none()
        && ability.effects.first()?.as_object() == Some(effect))
    .then_some(())
}

pub(crate) fn root(ctx: &LoweringContext<'_>, effect: &serde_json::Map<String, Value>) -> bool {
    exact_root(ctx, effect).is_some()
}
