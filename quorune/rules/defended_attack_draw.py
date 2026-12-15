"""One intervening draw for an opponent's grouped attack on a defender."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..attack_transition_model import AttackRecipientKind
from ..native_rules import native
from ..replacement.immutable import FrozenMap
from .attack_recipient_continuity import (
    ATTACK_RECIPIENT_DEPARTURES, declaration_for_recipient_tracking,
    new_attack_recipient_tracking, original_attack_recipients_at_recheck,
)
from .attacking_opponent_library_exile import ATTACKED_PLAYER_OR_WALKER_EVENT, player_or_walker_defenders


DECLARATION_DRAW_TEMPLATE = "fixed-defender-declaration-draw-v1"
DEFENDED_ATTACK_DRAW_CAPABILITY = "trigger.condition.defended_attack_recipient_continuity"
DEFENDED_ATTACK_DRAW_FIELD = "defended_declared_attack_count"
DEFENDED_ATTACK_DRAW_COVERAGE = "defended-attack-draw-intervening"
DEFENDED_ATTACK_DRAW_VARIANT = "opponent_group_attack_controller_or_their_planeswalkers"
_COUNT_LEAF = FrozenMap({"field": DEFENDED_ATTACK_DRAW_FIELD, "op": "gte", "value": 2})
_DRAW = FrozenMap({"op": "draw", "player": "$controller", "count": 1, "private": True})
_COUNTED_KINDS = {AttackRecipientKind.PLAYER, AttackRecipientKind.PLANESWALKER}


def defended_attack_draw_condition():
    return {"all": [{"field": "defender", "op": "eq", "value": "$source.controller"}, dict(_COUNT_LEAF)]}


def _uses_count(value):
    if isinstance(value, Mapping):
        return value.get("field") == DEFENDED_ATTACK_DRAW_FIELD or any(_uses_count(term) for term in value.values())
    return isinstance(value, (list, tuple)) and any(_uses_count(term) for term in value)


def defended_attack_draw_runtime_dependencies(program):
    if getattr(program, "provenance", {}).get("template_id") == DECLARATION_DRAW_TEMPLATE:
        from .attacking_opponent_library_exile import attack_top_exile_condition

        if (len(program.effects) != 1 or type(program.effects[0].get("count")) is not int
                or program.effects[0].get("private") is not True
                or DEFENDED_ATTACK_DRAW_COVERAGE in program.coverage
                or DEFENDED_ATTACK_DRAW_CAPABILITY in program.capability_dependencies
                or "intervening_condition" in program.coverage
                or not native.native_closed_turn_result(
                    program, ("trigger:", ATTACKED_PLAYER_OR_WALKER_EVENT, "battlefield"),
                    ((dict(_DRAW),), None, attack_top_exile_condition()),
                    (CURRENT_ABILITY_FRAGMENT_COVERAGE,), DECLARATION_DRAW_TEMPLATE,
                )):
            raise ValueError("Declared defender draw requires the original defender and one private draw")
        return ("trigger.event.normalized_public_action", "trigger.effect.fixed_event",
                "trigger.placement.apnap", "zone.draw.library_to_hand")
    condition = program.event_condition
    if (DEFENDED_ATTACK_DRAW_COVERAGE not in program.coverage
            and DEFENDED_ATTACK_DRAW_CAPABILITY not in program.capability_dependencies and not _uses_count(condition)):
        return ()
    if ((program.event, program.active_zone) != (ATTACKED_PLAYER_OR_WALKER_EVENT, "battlefield")
            or not {DEFENDED_ATTACK_DRAW_COVERAGE, "intervening_condition",
                    CURRENT_ABILITY_FRAGMENT_COVERAGE} <= set(program.coverage)
            or not isinstance(condition, Mapping) or FrozenMap(condition) != FrozenMap(defended_attack_draw_condition())
            or type(condition["all"][1]["value"]) is not int or program.target_schema is not None
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None or len(program.effects) != 1
            or FrozenMap(program.effects[0]) != _DRAW or type(program.effects[0]["count"]) is not int
            or program.effects[0]["private"] is not True):
        raise ValueError("A defended attack draw requires one original opponent declaration and a private draw")
    return (DEFENDED_ATTACK_DRAW_CAPABILITY, "trigger.event.normalized_public_action",
            "trigger.placement.apnap", "zone.draw.library_to_hand")


def _occurrence(context):
    event = declaration_for_recipient_tracking(context)
    defender = context.get("defender")
    if defender not in player_or_walker_defenders(event):
        raise ValueError("Defended attack draw lost the original grouped defender")
    return event


def _count_defended(recipients, controller):
    return sum(recipient is not None and recipient.kind in _COUNTED_KINDS
               and recipient.defending_player == controller for recipient in recipients)


def defended_attack_count_actual(condition, context, controller):
    if FrozenMap(condition) != _COUNT_LEAF or type(condition["value"]) is not int:
        raise ValueError("Defended attack draw requires its original two-creature predicate")
    event = _occurrence(context)
    if context["defender"] != controller:
        return 0
    return _count_defended((assignment.recipient for assignment in event.assignments), controller)


def defended_attack_draw_trigger_context(program, event, context):
    if DEFENDED_ATTACK_DRAW_COVERAGE not in program.coverage:
        return {}
    defended_attack_draw_runtime_dependencies(program)
    if event != ATTACKED_PLAYER_OR_WALKER_EVENT:
        raise ValueError("Defended attack tracking requires the actual grouped attack")
    return {ATTACK_RECIPIENT_DEPARTURES: new_attack_recipient_tracking(_occurrence(context))}


def recheck_defended_attack_draw(host, program, context, controller):
    defended_attack_draw_runtime_dependencies(program)
    if context.get("event") != ATTACKED_PLAYER_OR_WALKER_EVENT or controller not in host.state.players:
        raise ValueError("Defended attack draw lost its occurrence or resolving controller")
    event = _occurrence(context)
    if _count_defended((assignment.recipient for assignment in event.assignments), context["defender"]) < 2:
        raise ValueError("A defended attack draw must have qualified at declaration")
    return _count_defended(original_attack_recipients_at_recheck(host, context), controller) >= 2
