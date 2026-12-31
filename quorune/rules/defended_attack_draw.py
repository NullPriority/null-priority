"""Draw and Aura results from declarations against a specific defender."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..attack_batch_model import (
    ATTACHED_PLAYER_ATTACK_VARIANT, DIRECT_PLAYER_ATTACK_CAPABILITY, DIRECT_PLAYER_ATTACK_EVENT,
    direct_player_attack_condition,
)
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


ENCHANTED_ATTACK_TEMPLATE = "controller-attacks-enchanted-player-life-and-draw-v1"
ENCHANTED_ATTACK_CAPABILITY = "trigger.attack.enchanted_opponent_lose_life_draw_gain_life"
ATTACKER_AURA_TEMPLATE = "attacked-controller-optional-attach-aura-to-attacker-v1"
ATTACKER_AURA_CAPABILITY = "trigger.attack.attacked_player_optional_reattach_aura"
_DIRECT_DEPENDENCIES = (DIRECT_PLAYER_ATTACK_CAPABILITY, "trigger.effect.fixed_event",
                        "trigger.event.normalized_public_action", "trigger.placement.apnap",
                        "attachment.reference.current_or_lki")


def attacker_aura_attachment():
    return {"op": "attach", "attachment_kind": "aura", "source": "$source.zone_object", "target": "$context.player"}


def attack_aura_result(template):
    """Use the declared player pair even if the attachment subsequently changes."""
    if template == ENCHANTED_ATTACK_TEMPLATE:
        condition = {"all": [
            direct_player_attack_condition("controller_attacks_player"),
            direct_player_attack_condition(ATTACHED_PLAYER_ATTACK_VARIANT),
        ]}
        effects = (
            {"op": "lose_life", "player": "$context.defender", "amount": 2},
            dict(_DRAW),
            {"op": "life", "player": "$controller", "delta": 2},
        )
        required = (*_DIRECT_DEPENDENCIES, ENCHANTED_ATTACK_CAPABILITY, "resolution.event_player.fixed_result",
                    "resolution.effect_sequence.fixed_clauses", "life.change.effect", "zone.draw.library_to_hand")
    elif template == ATTACKER_AURA_TEMPLATE:
        condition = direct_player_attack_condition("opponent_attacks_controller")
        effects = ({"op": "offer_optional_effect", "player": "$controller", "effects": [attacker_aura_attachment()]},)
        required = (*_DIRECT_DEPENDENCIES, ATTACKER_AURA_CAPABILITY, "effect.choice.optional_fixed",
                    "attachment.action.fixed_source", "attachment.aura.typed_restriction")
    else:
        raise ValueError("Unknown attack Aura result")
    return condition, effects, required


def attack_aura_dependencies(program):
    template = getattr(program, "provenance", {}).get("template_id")
    deps = getattr(program, "capability_dependencies", ())
    if template not in (ENCHANTED_ATTACK_TEMPLATE, ATTACKER_AURA_TEMPLATE):
        if ENCHANTED_ATTACK_CAPABILITY in deps or ATTACKER_AURA_CAPABILITY in deps:
            raise ValueError("Attack Aura result lost its direct attack template")
        if getattr(program, "event", None) == DIRECT_PLAYER_ATTACK_EVENT:
            from .effect_shape_walkers import nested_effects

            if any(effect.get("op") == "attach" and effect.get("target") == "$context.player"
                   for effect in nested_effects(program.effects)):
                raise ValueError("An attacker attachment requires the original Aura declaration")
        return ()
    condition, effects, required = attack_aura_result(template)
    if ({"intervening_condition", "one_or_more_event_batch"}.intersection(program.coverage)
            or not native.native_closed_turn_result(
                program, ("trigger:", DIRECT_PLAYER_ATTACK_EVENT, "battlefield"),
                (effects, None, condition), (CURRENT_ABILITY_FRAGMENT_COVERAGE,), template,
            )):
        raise ValueError("Attack Aura requires its exact declared players, original source and ordered result")
    if template == ENCHANTED_ATTACK_TEMPLATE:
        loss, draw, gain = program.effects
        if (type(loss["amount"]) is not int or type(gain["delta"]) is not int
                or type(draw["count"]) is not int or draw["private"] is not True):
            raise ValueError("Enchanted player attack requires two fixed life changes and one private draw")
    return required


def is_closed_attack_aura(program):
    from .rdup_5_common import is_closed_native_program

    return is_closed_native_program(attack_aura_dependencies, program)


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
