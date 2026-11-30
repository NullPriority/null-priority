"""Damage based on the scheduled player's current undeclared creature incarnations."""

from collections.abc import Mapping

from ..affected_permanents import AffectedPermanentSetSpec, PermanentControllerRelation, select_affected_permanents
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import thaw_value
from ..turn_history import current_turn_history_events
from .effect_shape_walkers import nested_effects


CAPABILITY = "damage.result.end_step_nonattacking_creatures"
VARIANT = "end_step_nonattacking_creatures"
TEMPLATE = "scheduled-end-step-nonattacking-creature-damage-v1"
_AMOUNT = {"kind": VARIANT, "schema_version": 1}
_CREATURES = AffectedPermanentSetSpec(
    query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
    controller_relation=PermanentControllerRelation.ACTOR,
)


def end_step_nonattacker_condition():
    return {"all": [{"field": "step", "op": "eq", "value": "end_step"}]}


def end_step_nonattacker_effect():
    return {"op": "damage", "source": "$source", "target": "$context.player", "amount": dict(_AMOUNT)}


def uses_end_step_nonattacker_damage(effect):
    amount = effect.get("amount") if isinstance(effect, Mapping) else None
    return isinstance(amount, Mapping) and amount.get("kind") == VARIANT


def end_step_nonattacker_node_capabilities(effects, target_schema, mechanics):
    from .scheduled_player_shapes import SCHEDULED_PLAYER_CAPABILITY, SCHEDULED_PLAYER_MECHANIC

    if (target_schema is not None or len(effects) != 1
            or thaw_value(effects[0]) != end_step_nonattacker_effect()
            or type(effects[0]["amount"]["schema_version"]) is not int
            or not {SCHEDULED_PLAYER_MECHANIC, "cr-120-damage"}.issubset(mechanics)):
        return ()
    return (CAPABILITY, SCHEDULED_PLAYER_CAPABILITY, "trigger.placement.apnap",
            "damage.amount.positive", "damage.result.player_life", "damage.source.stack_current_or_lki")


def end_step_nonattacker_runtime_dependencies(program):
    from .scheduled_player_shapes import SCHEDULED_PLAYER_DEPARTURE_COVERAGE

    if (CAPABILITY not in program.capability_dependencies and not any(uses_end_step_nonattacker_damage(effect)
            for effect in nested_effects((program.effects, program.handlers)))):
        return ()
    required = end_step_nonattacker_node_capabilities(program.effects, program.target_schema, program.coverage)
    if (not required or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or thaw_value(program.event_condition) != end_step_nonattacker_condition()
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
            or SCHEDULED_PLAYER_DEPARTURE_COVERAGE not in program.coverage
            or "intervening_condition" in program.coverage):
        raise ValueError("Nonattacker damage requires the original untargeted end-step trigger")
    return required


def bind_end_step_nonattacker_damage(host, item, effect):
    if not uses_end_step_nonattacker_damage(effect):
        return effect
    seat = item.context.get("player")
    state = host.state
    if (item.kind != "triggered_ability" or item.targets
            or (item.context.get("event"), item.context.get("phase"), item.context.get("step"))
            != ("step.begin", "ending", "end_step")
            or (state.phase, state.step, state.active_player) != ("ending", "end_step", seat)
            or type(seat) is not str or seat not in state.players
            or thaw_value(effect) != end_step_nonattacker_effect()
            or type(effect["amount"]["schema_version"]) is not int):
        raise ValueError("Nonattacker damage lost its original scheduled player or instruction")
    if not state.players[seat].in_game:
        return None
    history = state.turn_history
    if history is None or history.turn_sequence != state.turn_sequence:
        raise ValueError("Nonattacker damage requires current committed attack history")
    declared = {event.object_incarnation for event in current_turn_history_events(
        history, turn_sequence=state.turn_sequence, kind="creature_attacked",
    )}
    creatures = select_affected_permanents(
        host.affected_permanent_object_rows(seat), _CREATURES, actor=seat,
        active_seats=host.affected_permanent_active_seats(), apnap_order=host.affected_permanent_apnap_order(),
    )
    amount = sum(row.logical_object_id not in declared for row in creatures)
    return {**effect, "target": seat, "amount": amount} if amount else None
