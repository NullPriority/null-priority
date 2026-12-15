"""Closed optional table choices followed by one whole-hand discard and draw."""

from collections.abc import Mapping

from ..discard_result_model import (
    DISCARD_RESULT_CAPABILITY, ordered_selected_hand_discard_effect,
)
from ..replacement.immutable import FrozenMap


OPERATION = "offer_optional_whole_hand_redraw"
MECHANIC = "optional-whole-hand-fixed-redraw"
CAPABILITY = "choice.hand.optional_apnap_whole_hand_redraw"
DEPENDENCIES = (
    CAPABILITY, DISCARD_RESULT_CAPABILITY, "zone.discard.whole_hand", "zone.draw.library_to_hand",
    "zone.graveyard.ordered_simultaneous_arrival",
)
ACCEPT = "discard_and_draw"
DECLINE = "decline"
_STAGE_FIELDS = {"player", "ordered_players", "answers"}
TARGET_DAMAGE_REDRAW_VERSION = 2
TABLE_REDRAW_THEN_DAMAGE_VERSION = 3
DAMAGE_CAPABILITY = "resolution.effect.optional_table_redraw_then_damage"
DAMAGE_DEPENDENCIES = (
    DAMAGE_CAPABILITY, "damage.amount.positive", "damage.result.player_life", "damage.source.stack_current_or_lki",
)
TARGET_DAMAGE_REDRAW_CAPABILITY = "choice.hand.controller_redraw_for_target_damage"
TARGET_DAMAGE_REDRAW_TEMPLATE = "optional-controller-hand-target-damage-redraw-v1"
TARGET_DAMAGE_REDRAW_DEPENDENCIES = (
    *DEPENDENCIES, TARGET_DAMAGE_REDRAW_CAPABILITY, "target.revalidate_resolution", "trigger.placement.apnap",
)


def target_damage_redraw_target_schema():
    return {"zones": ["player"], "categories": ["player"], "count": 1, "player_relation": "opponent"}


def target_damage_redraw_effect():
    return {"op": OPERATION, "schema_version": TARGET_DAMAGE_REDRAW_VERSION,
            "actor": "$controller", "target": "$target.0"}


def is_target_damage_redraw(effect):
    return effect.get("op") == OPERATION and effect.get("schema_version") == TARGET_DAMAGE_REDRAW_VERSION


def target_damage_redraw_program_dependencies(program):
    effects = tuple(program.effects)
    if not any(is_target_damage_redraw(effect) for effect in effects):
        return ()
    required = optional_whole_hand_redraw_node_capabilities(
        effects=effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if (not required or (program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
            or not program.ability_id.startswith("trigger:") or program.handlers
            or program.event_condition is not None or program.cost_schema is not None):
        raise ValueError("Target damage redraw requires the original self-entry trigger")
    return required


def bind_target_damage_redraw(host, effect, item, *, resolve_target):
    from ..damage_turn_history import committed_damage_to_player_this_turn

    if FrozenMap(effect) != FrozenMap(target_damage_redraw_effect()) or type(effect.get("schema_version")) is not int:
        raise ValueError("Target damage redraw requires its original opponent target")
    program = host.semantics.get(item.semantic_key)
    if program is None or not host.semantic_program_is_current_trusted(program):
        raise ValueError("Target damage redraw has no current trusted trigger")
    required = target_damage_redraw_program_dependencies(program)
    target = resolve_target(effect["target"])
    if (item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or target not in host.active_seats or target == item.controller or item.targets != [target]
            or not required or not set(required) <= set(program.capability_dependencies)):
        raise ValueError("Target damage redraw lost its original scope or legal opponent")
    amount = committed_damage_to_player_this_turn(host.state, target)
    if type(amount) is not int or amount < 0:
        raise ValueError("Target damage redraw requires the current committed damage journal")
    return {"op": OPERATION, "schema_version": TARGET_DAMAGE_REDRAW_VERSION,
            "actor": item.controller, "count": amount}


def redraw_player_order(effect, *, controller, apnap_order):
    if is_target_damage_redraw(effect):
        if controller not in apnap_order:
            raise ValueError("Target damage redraw requires its active controller")
        return (controller,)
    return tuple(apnap_order)


def optional_whole_hand_redraw_effect(count, *, actor="$controller", damage=False):
    if type(count) is not int or count < 1 or type(damage) is not bool or damage and count != 5:
        raise ValueError("A whole-hand redraw requires its exact fixed draw count and follow-up")
    return {"op": OPERATION, "schema_version": TABLE_REDRAW_THEN_DAMAGE_VERSION if damage else 1,
            "actor": actor, "count": count}


def validate_optional_whole_hand_redraw_effect(effect, *, resolved=False):
    if not isinstance(effect, Mapping) or effect.get("op") != OPERATION:
        raise ValueError("Expected a whole-hand redraw instruction")
    actor = effect.get("actor")
    count = effect.get("count")
    if (type(actor) is not str or not actor or type(effect.get("schema_version")) is not int
            or (not resolved and actor != "$controller") or (resolved and actor.startswith("$"))):
        raise ValueError("The whole-hand redraw requires its original controller")
    if is_target_damage_redraw(effect):
        if not resolved or type(count) is not int or count < 0:
            raise ValueError("Target damage redraw requires a bound nonnegative draw count")
        expected = {"op": OPERATION, "schema_version": TARGET_DAMAGE_REDRAW_VERSION,
                    "actor": actor, "count": count}
    else:
        expected = optional_whole_hand_redraw_effect(
            count, actor=actor, damage=effect["schema_version"] == TABLE_REDRAW_THEN_DAMAGE_VERSION,
        )
    value = {key: child for key, child in effect.items() if not resolved or key not in _STAGE_FIELDS}
    if FrozenMap(value) != FrozenMap(expected):
        raise ValueError("The whole-hand redraw instruction has unknown fields")
    if resolved and _STAGE_FIELDS.intersection(effect) and not _STAGE_FIELDS <= set(effect):
        raise ValueError("The whole-hand redraw choice is incomplete")
    return count


def optional_whole_hand_redraw_node_capabilities(*, effects, target_schema, mechanic_ids, **_):
    if len(effects) == 1 and is_target_damage_redraw(effects[0]):
        if ("cr-115-targets" not in mechanic_ids or MECHANIC not in mechanic_ids
                or not isinstance(target_schema, Mapping) or type(target_schema.get("count")) is not int
                or FrozenMap(target_schema) != FrozenMap(target_damage_redraw_target_schema())
                or type(effects[0].get("schema_version")) is not int
                or FrozenMap(effects[0]) != FrozenMap(target_damage_redraw_effect())):
            return ()
        return TARGET_DAMAGE_REDRAW_DEPENDENCIES
    if target_schema is not None or len(effects) != 1 or MECHANIC not in mechanic_ids:
        return ()
    try:
        validate_optional_whole_hand_redraw_effect(effects[0])
    except (TypeError, ValueError):
        return ()
    return (*DEPENDENCIES, *DAMAGE_DEPENDENCIES) if effects[0]["schema_version"] == TABLE_REDRAW_THEN_DAMAGE_VERSION else DEPENDENCIES


def is_table_damage_redraw(effect):
    return effect.get("op") == OPERATION and effect.get("schema_version") == TABLE_REDRAW_THEN_DAMAGE_VERSION


def table_damage_redraw_program_dependencies(program):
    if (DAMAGE_CAPABILITY not in program.capability_dependencies
            and not any(is_table_damage_redraw(effect) for effect in program.effects)):
        return ()
    required = optional_whole_hand_redraw_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if (DAMAGE_CAPABILITY not in required or (program.event, program.active_zone) != ("resolve", "stack")
            or not program.ability_id.startswith("spell:") or program.cost_schema is not None
            or program.handlers or program.event_condition is not None):
        raise ValueError("Table redraw damage requires its original complete optional spell result")
    return required


def redraw_stage(effect, *, controller, order):
    count = validate_optional_whole_hand_redraw_effect(effect, resolved=True)
    if effect["actor"] != controller or controller not in order:
        raise ValueError("The whole-hand redraw lost its resolving controller")
    if "player" not in effect:
        return count, ()
    answers = effect["answers"]
    if (not isinstance(effect["ordered_players"], (list, tuple)) or tuple(effect["ordered_players"]) != order
            or not isinstance(answers, (list, tuple)) or len(answers) >= len(order)
            or any(type(answer) is not str or answer not in (ACCEPT, DECLINE) for answer in answers)
            or effect["player"] != order[len(answers)]):
        raise ValueError("The whole-hand redraw changed its ordered choices")
    return count, tuple(answers)


def redraw_followups(effect, *, order, answers, count):
    if len(answers) < len(order):
        return (FrozenMap({**effect, "player": order[len(answers)], "ordered_players": order, "answers": answers}),)
    accepted = tuple(seat for seat, answer in zip(order, answers, strict=True) if answer == ACCEPT)
    if not accepted:
        return ()
    discard = ordered_selected_hand_discard_effect(effect["actor"], accepted)
    if count == 0:
        return (FrozenMap(discard),)
    draw = {"op": "draw_each_player", "players": accepted, "count": count, "private": True}
    results = (FrozenMap(discard), FrozenMap(draw))
    if effect["schema_version"] == TABLE_REDRAW_THEN_DAMAGE_VERSION:
        from ..announced_damage import ANNOUNCED_DAMAGE_EFFECT_FIELD, AllocatedDamageRecipient

        opponents = tuple(seat for seat in accepted if seat != effect["actor"])
        if opponents:
            damage = {
                "op": "damage_fixed_set", "source": "$source", "amount": 5 * len(opponents),
                ANNOUNCED_DAMAGE_EFFECT_FIELD: tuple(
                    AllocatedDamageRecipient(seat, None, 5).to_dict() for seat in opponents
                ),
            }
            return (*results, FrozenMap(damage))
    return results
