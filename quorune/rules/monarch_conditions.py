"""Intervening monarch predicates on a scheduled step or a declared attack."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..attack_transition_model import AttackTransitionEvent
from ..replacement.immutable import thaw_value
from ..team import TeamLedger
from .condition_schema_common import controller_step_condition, opponent_player_target_schema

END_CAPABILITY = "trigger.end_step.if_no_monarch_target_opponent_becomes_monarch"
ATTACK_CAPABILITY = "trigger.attack_opponent.if_monarch_pump_plus1_trample"
END_TEMPLATE = "unclaimed-monarch-opponent-end-step-v1"
ATTACK_TEMPLATE = "attack-opposing-monarch-growth-v1"
EMPTY_FIELD = "no_current_monarch"
ATTACK_FIELD = "attacked_opponent_is_monarch"
COVERAGE = (CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition")
_COMMON = ("cr-603-handling-triggered-abilities", "cr-725-the-monarch")
_SHARED = ("trigger.condition.fixed_public_state", "trigger.effect.fixed_event",
           "trigger.placement.apnap", "variant.monarch.designate")


def no_monarch_leaf():
    return {"field": EMPTY_FIELD, "op": "eq", "value": True}


def _attacked_monarch_leaf():
    return {"field": ATTACK_FIELD, "op": "eq", "value": True}


def end_step_descriptor():
    step = controller_step_condition("end_step")
    return {
        "event": "step.begin", "template_id": END_TEMPLATE,
        "event_condition": {"all": [*step["all"], no_monarch_leaf()]},
        "effects": ({"op": "become_monarch", "player": "$target.0"},),
        "target_schema": opponent_player_target_schema(),
        "mechanics": (*_COMMON, "cr-115-targets"),
        "dependencies": (END_CAPABILITY, "target.revalidate_resolution", *_SHARED),
    }


def attack_descriptor():
    from .attack_event_results import attack_event_characteristic_capabilities

    effects = ({
        "op": "apply_source_characteristics_until_end_of_turn", "card": "$event.permanent_object",
        "power": 1, "toughness": 1, "keywords": ["Trample"],
        "set_card_types": None, "set_subtypes": None, "set_colors": None,
        "base_power": None, "base_toughness": None,
    },)
    mechanics = (*_COMMON, "cr-611-continuous-effects", "fixed-source-characteristics-until-end-of-turn", "trample")
    result = attack_event_characteristic_capabilities(
        effects=effects, target_schema=None, mechanic_ids=mechanics,
    )
    if not result:
        raise ValueError("The declared attacker requires a closed temporary characteristic result")
    return {
        "event": "creature.attacks", "template_id": ATTACK_TEMPLATE,
        "event_condition": _attacked_monarch_leaf(), "effects": effects,
        "target_schema": None, "mechanics": mechanics,
        "dependencies": (ATTACK_CAPABILITY, "trigger.event.normalized_public_action",
                         "combat.damage.assignment.trample", *_SHARED, *result),
    }


def runtime_dependencies(program):
    from ..util import stable_json

    declared = getattr(program, "capability_dependencies", ())
    template = getattr(program, "provenance", {}).get("template_id")
    condition = getattr(program, "event_condition", None)
    field = condition.get("field") if condition else None
    if END_CAPABILITY in declared or template == END_TEMPLATE or (
        program.event == "step.begin" and condition == end_step_descriptor()["event_condition"]
    ):
        shape = end_step_descriptor()
    elif ATTACK_CAPABILITY in declared or template == ATTACK_TEMPLATE or field == ATTACK_FIELD:
        shape = attack_descriptor()
    else:
        return ()
    if (template != shape["template_id"] or program.event != shape["event"]
            or program.active_zone != "battlefield" or not program.ability_id.startswith("trigger:")
            or program.trigger_limit is not None or program.handlers or program.cost_schema is not None
            or not set(COVERAGE).issubset(program.coverage)
            or not set(shape["mechanics"]).issubset(program.coverage)
            or set(declared).intersection({ATTACK_CAPABILITY, END_CAPABILITY}) != {shape["dependencies"][0]}
            or any(stable_json(thaw_value(getattr(program, key))) != stable_json(shape[key])
                   for key in ("effects", "target_schema", "event_condition"))):
        raise ValueError("Monarch trigger lost its exact occurrence, condition, target or result")
    return shape["dependencies"]


def _attacks_opposing_monarch(host, context, controller):
    from .attack_batches import attacks_current_monarch, declared_attack_groups

    transition = AttackTransitionEvent.from_dict(context.get("attack_transition"))
    groups = declared_attack_groups(transition)
    member = next(((card, recipient) for card, recipient in groups.members()
                   if card.reference == context.get("card")), None)
    if member is None:
        raise ValueError("The attacking creature is missing from its sealed declaration")
    card, recipient = member
    if (transition.transition_id != context.get("event_id")
            or card.controller != context.get("controller")
            or recipient.reference != context.get("defender")
            or recipient.defending_player != context.get("defending_player")
            or recipient.kind.value != context.get("attacked_recipient_kind", recipient.kind.value)):
        raise ValueError("Attack recipient disagrees with the sealed declaration")
    return (attacks_current_monarch(recipient, host.state.monarch)
            and recipient.reference in host.active_seats
            and TeamLedger.read(host.state).are_opponents(controller, recipient.reference))


def condition_holds(host, condition, context, controller):
    if condition.get("value") is not True:
        raise ValueError("A monarch predicate requires an exact boolean")
    if condition == no_monarch_leaf():
        return host.state.monarch is None
    if condition == _attacked_monarch_leaf():
        return _attacks_opposing_monarch(host, context, controller)
    raise ValueError("Malformed monarch predicate")


def recheck(host, program, context, controller):
    if program.event == "permanent.enter.self" and program.event_condition == no_monarch_leaf():
        if context.get("event") != "permanent.enter":
            raise ValueError("An unclaimed monarch entry lost its event")
        return condition_holds(host, program.event_condition, context, controller)
    if not {END_CAPABILITY, ATTACK_CAPABILITY}.intersection(program.capability_dependencies):
        return None
    if not runtime_dependencies(program) or context.get("event") != program.event:
        raise ValueError("Monarch check lost its original trigger")
    if program.event == "step.begin":
        if context.get("step") != "end_step" or context.get("player") != controller:
            raise ValueError("Monarch designation lost its original controller's end step")
        return host.state.monarch is None
    return _attacks_opposing_monarch(host, context, controller)
