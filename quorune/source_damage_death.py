from __future__ import annotations

"""Match committed current-turn damage to the exact departing creature."""

from .turn_history import current_turn_history_events
from .errors import GameRuleError

SOURCE_DAMAGE_DEATH_FIELD = 'source_dealt_damage_to_dead_incarnation_this_turn'
SOURCE_DAMAGE_DEATH_CAPABILITY = 'trigger.event.source_damage_death_history'


OPPOSING_DEATH_DRAW_CAPABILITY = "trigger.dies.opponent_creature_damaged_by_source_this_turn_draw"
OPPOSING_DEATH_DRAW_TEMPLATE = "fixed-typed-effect-damaged-opposing-creature-death-draw-v1"
OPPOSING_DEATH_DRAW_COVERAGE = "intervening_damage_to_departing_creature"
OPPOSING_DEATH_FIELD = "departing_creature_controller_is_source_opponent"


def opposing_death_draw_condition():
    return {"all": [
        {"field": OPPOSING_DEATH_FIELD, "op": "eq", "value": True},
        {"field": SOURCE_DAMAGE_DEATH_FIELD, "op": "eq", "value": True},
    ]}


def previous_controller_is_opponent(host, source, context):
    from .team import TeamLedger

    player = context.get("previous_controller")
    if (context.get("from") != "battlefield" or context.get("to") != "graveyard"
            or type(player) is not str or player not in host.state.players
            or context.get("controller") != player or "creature" not in context.get("types", ())):
        raise GameRuleError("Opponent death requires the sealed departing creature and controller")
    return TeamLedger.read(host.state).are_opponents(source.controller, player)


def opposing_death_draw_dependencies(program):
    """Validate the private draw and the two independent occurrence predicates."""
    template = (getattr(program, "provenance", None) or {}).get("template_id")
    marked = OPPOSING_DEATH_DRAW_COVERAGE in getattr(program, "coverage", ())
    declared = OPPOSING_DEATH_DRAW_CAPABILITY in getattr(program, "capability_dependencies", ())
    if not marked and not declared and template != OPPOSING_DEATH_DRAW_TEMPLATE:
        if getattr(program, "event", None) != "creature.dies":
            return ()
        from collections.abc import Mapping

        condition = program.event_condition or {}
        if not isinstance(condition, Mapping) or not any(
            isinstance(node, Mapping) and node.get("field") == OPPOSING_DEATH_FIELD
            for node in condition.get("all", ())
        ):
            return ()
    from .ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from .replacement.immutable import immutable_fingerprint

    draw = {"op": "draw", "player": "$controller", "count": 1, "private": True}
    if (not marked or not program.ability_id.startswith("trigger:") or template != OPPOSING_DEATH_DRAW_TEMPLATE
            or (program.event, program.active_zone) != ("creature.dies", "battlefield")
            or not {"intervening_condition", CURRENT_ABILITY_FRAGMENT_COVERAGE} <= set(program.coverage)
            or program.handlers or program.trigger_limit is not None or program.cost_schema is not None
            or program.target_schema is not None or len(program.effects) != 1
            or immutable_fingerprint(program.event_condition) != immutable_fingerprint(opposing_death_draw_condition())
            or immutable_fingerprint(program.effects[0]) != immutable_fingerprint(draw)):
        raise ValueError("An opposing damaged creature death requires its original source and one private draw")
    return (OPPOSING_DEATH_DRAW_CAPABILITY, SOURCE_DAMAGE_DEATH_CAPABILITY, "trigger.event.normalized_zone_change",
            "trigger.effect.fixed_event", "trigger.placement.apnap", "zone.draw.library_to_hand")


def recheck_opposing_death_draw(host, program, context, source_object_id):
    """Only the damage history is intervening. Opposing control was determined at death."""
    from .target_source import TARGETING_SOURCE_CONTEXT, TargetingSourceBinding

    opposing_death_draw_dependencies(program)
    if (context.get("event"), context.get("from"), context.get("to")) != ("creature.dies", "battlefield", "graveyard"):
        raise ValueError("Missing original creature death")
    dealer = TargetingSourceBinding.from_dict(context.get(TARGETING_SOURCE_CONTEXT))
    if (dealer.zone != "battlefield" or dealer.object_id != source_object_id
            or context.get("source_logical_object_id", dealer.logical_object_id) != dealer.logical_object_id):
        raise ValueError("Damage-qualified draw lost its original observer")
    return source_damage_death_matches(host, dealer, context)


def source_damage_death_matches(host, source, context):
    target = context.get('card_object_identity')
    if type(target) is not str or not target:
        raise GameRuleError('Damage-qualified death requires sealed departing incarnation')
    history = host.state.turn_history
    if history is None or history.schema_version != 1 or history.turn_sequence != host.state.turn_sequence:
        raise GameRuleError('Damage-qualified death requires current typed damage history')
    return any(event.object_incarnation == source.logical_object_id
        and event.target_object_incarnation == target and event.amount > 0
        for event in current_turn_history_events(history, turn_sequence=host.state.turn_sequence,
            kind='permanent_damaged'))
