"""One grouped declaration containing the source or an owned physical commander."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..attack_transition_model import AttackTransitionEvent
from ..attacking_opponent_model import AttackingOpponentScope, OpponentAttackDestination
from ..commander import current_commander_objects
from ..replacement.immutable import thaw_value
from .per_opponent_attacking_tokens import OPPONENT_TOKEN_SCOPE_FIELD, per_opponent_attacking_token_closure


CAPABILITY = "trigger.event.declared_source_or_own_commander"
FIELD = "declared_source_or_own_commander"
EVENT = "creature.attacks"
TEMPLATE = "fixed-source-or-own-commander-attack-v1"
DEPENDENCIES = (CAPABILITY, "state_query.commander.designation", "trigger.event.normalized_public_action",
                "trigger.effect.fixed_event", "trigger.placement.apnap")


def source_commander_attack_condition():
    return {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": FIELD, "op": "truthy", "value": True},
    ]}


def source_commander_attack_dependencies(effects, target_schema):
    if len(effects) != 1 or target_schema is not None:
        return ()
    try:
        token, = effects
        owners, _ = per_opponent_attacking_token_closure(token)
        scope = AttackingOpponentScope.from_dict(token[OPPONENT_TOKEN_SCOPE_FIELD])
    except (ValueError, TypeError, KeyError):
        return ()
    if scope.destination is not OpponentAttackDestination.PLAYER or token["quantity"] <= 0:
        return ()
    return (*DEPENDENCIES, *owners)


def source_commander_attack_runtime_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies
            and not _has_source_commander_attack_field(program.event_condition)):
        return ()
    required = source_commander_attack_dependencies(program.effects, program.target_schema)
    if (not required or (program.event, program.active_zone) != (EVENT, "battlefield")
            or thaw_value(program.event_condition) != source_commander_attack_condition()
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
            or program.destination is not None
            or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, "one_or_more_event_batch"} <= set(program.coverage)):
        raise ValueError("The source-or-commander result requires its complete grouped declaration")
    return required


def _has_source_commander_attack_field(value):
    from collections.abc import Mapping

    if isinstance(value, Mapping):
        return value.get("field") == FIELD or any(_has_source_commander_attack_field(child) for child in value.values())
    return isinstance(value, (tuple, list)) and any(_has_source_commander_attack_field(child) for child in value)


def source_commander_attack_holds(host, source, condition, context):
    if thaw_value(condition) != source_commander_attack_condition()["all"][1]:
        raise ValueError("Source-or-commander qualification requires its exact declared condition")
    event = AttackTransitionEvent.from_dict(context.get("attack_transition"))
    if (not event.assignments or event.transition_id != context.get("event_id")
            or event.active_player != context.get("controller")):
        raise ValueError("Source-or-commander qualification requires its sealed nonempty declaration")
    if event.active_player != source.controller:
        return False
    members = {row.object_id: row for row in event.participants}
    first = members[event.assignments[0].attacker_object_id]
    if context.get("card") != first.reference:
        return False
    commanders = {card.object_id for card in current_commander_objects(host.state, event.active_player)}
    qualifies = False
    for assignment in event.assignments:
        participant = members[assignment.attacker_object_id]
        attacker = host.state.cards.get(participant.object_id)
        if (attacker is None or attacker.zone != "battlefield" or attacker.phased_out
                or attacker.logical_object_id != participant.logical_object_id or attacker.ref != participant.reference
                or participant.controller != event.active_player or attacker.controller != event.active_player):
            raise ValueError("A sealed declared attacker changed before source-or-commander qualification")
        qualifies |= ((attacker.object_id, attacker.logical_object_id) == (source.object_id, source.logical_object_id)
                      or attacker.object_id in commanders)
    return qualifies
