"""One optional draw and discard for the distinct players from a committed combat batch."""

from collections.abc import Mapping

from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap, thaw_value


EVENT = "damage.dealt.controlled_subtype_combat_opponents"
MECHANIC = "controlled-subtype-combat-opponents-draw-discard"
TEMPLATE = "controlled-subtype-combat-opponents-draw-discard-v1"
CAPABILITY = "trigger.result.controlled_subtype_combat_opponents_draw_discard"
FIELD = "grouped_combat_opponent_draw_discard"
DEPENDENCIES = (
    CAPABILITY, "trigger.event.normalized_damage", "trigger.effect.fixed_event", "trigger.placement.apnap",
    "effect.choice.optional_fixed", "zone.draw.library_to_hand", "choice.affected_player.fixed_discard",
    "zone.change.destination_replacement",
)


def condition():
    return {"all": [
        {"field": "source_controller", "op": "eq", "value": "$source.controller"},
        {"field": "source_subtypes", "op": "contains_any", "value": ["zombie"]},
        {"field": "combat", "op": "eq", "value": True},
    ]}


def effect(*, player="$controller", count=1):
    return {"op": "offer_optional_effect", "player": player, FIELD: 1, "effects": [
        {"op": "draw", "player": player, "count": count, "private": True},
        {"op": "choose_cards_apnap", "actor": player, "players": [player], "zone": "hand",
         "predicate": ObjectQuerySpec(zones=("hand",)).to_dict(), "count": count, "then": "discard",
         "hidden": True, "prompt": "Choose the required cards to discard."},
    ]}


def uses_result(value):
    return isinstance(value, Mapping) and FIELD in value


def validate_bound_effect(value, player):
    if not uses_result(value) or type(value.get(FIELD)) is not int:
        raise ValueError("Grouped combat draw and discard requires its exact version")
    children = value.get("effects")
    if not isinstance(children, (list, tuple)) or len(children) != 2 or not all(
        isinstance(child, Mapping) and type(child.get("count")) is int for child in children
    ):
        raise ValueError("Grouped combat requires the complete private draw and discard")
    count = children[0]["count"]
    if count <= 0 or children[0].get("private") is not True or children[1].get("hidden") is not True or (
        FrozenMap(value) != FrozenMap(effect(player=player, count=count))
    ):
        raise ValueError("Grouped combat draw and discard must use the same original opponent total")
    return children


def node_dependencies(effects, target_schema, mechanics):
    if (target_schema is not None or len(effects) != 1 or MECHANIC not in mechanics
            or FrozenMap(effects[0]) != FrozenMap(effect())):
        return ()
    validate_bound_effect(effects[0], "$controller")
    return DEPENDENCIES


def runtime_dependencies(program):
    required = node_dependencies(program.effects, program.target_schema, program.coverage)
    if (not required or (program.event, program.active_zone) != (EVENT, "battlefield")
            or not program.ability_id.startswith("trigger:") or thaw_value(program.event_condition) != condition()
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None):
        raise ValueError("Grouped combat draw and discard requires the original controlled Zombie damage batch")
    return required


def bind(host, item, raw):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    context = item.context
    players = context.get("damaged_opponents")
    amount = context.get("amount")
    if (program is None or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)
            or item.kind not in {"triggered_ability", "triggered_ability_copy"} or item.targets
            or context.get("currently_resolving") is not True or context.get("event") != EVENT
            or context.get("combat") is not True or tuple(context.get("source_subtypes") or ()) != ("zombie",)
            or not isinstance(players, (tuple, list)) or any(type(player) is not str or not player for player in players)
            or type(amount) is not int or amount <= 0 or list(players) != sorted(set(players)) or amount != len(players)
            or context.get("source_controller") in players or FrozenMap(raw) != FrozenMap(effect())):
        raise ValueError("Grouped combat draw and discard lost the original distinct opponents")
    return effect(player=item.controller, count=amount)
