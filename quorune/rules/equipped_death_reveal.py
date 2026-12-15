from __future__ import annotations

"""Use a committed equipped creature's departure types to stop an optional public reveal."""

from collections.abc import Mapping

from ..reveal_until_library_selection_model import REVEAL_UNTIL_CAPABILITY, REVEAL_UNTIL_OPERATION
from ..replacement.immutable import FrozenMap
from ..shared_creature_type_model import canonical_creature_types


VERSION = 5
CAPABILITY = "library.select.equipped_death_shared_creature_type"
TEMPLATE = "equipped-death-shared-creature-type-reveal-v1"
DEPENDENCIES = (
    CAPABILITY, REVEAL_UNTIL_CAPABILITY, "library.select.fixed_controller",
    "attachment.reference.current_or_lki", "effect.choice.optional_fixed",
    "trigger.event.normalized_zone_change", "trigger.effect.fixed_event", "trigger.placement.apnap",
)


def condition():
    return {"field": "attachments", "op": "contains_any", "value": ["$source.ref"]}


def instruction(*, player="$controller"):
    return {"op": REVEAL_UNTIL_OPERATION, "schema_version": VERSION, "player": player}


def uses_instruction(effect):
    return isinstance(effect, Mapping) and effect.get("op") == REVEAL_UNTIL_OPERATION and effect.get("schema_version") == VERSION


def payload_dependencies(effect):
    if type(effect.get("schema_version")) is not int or FrozenMap(effect) != FrozenMap(instruction()):
        raise ValueError("Equipped death reveal needs the original controller and its exact instruction")
    return DEPENDENCIES


def program_dependencies(program):
    from .effect_shape_walkers import nested_effects
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..reveal_until_library_selection_model import REVEAL_UNTIL_MECHANIC

    if not (CAPABILITY in program.capability_dependencies
            or any(uses_instruction(effect) for effect in nested_effects((program.effects, program.handlers)))):
        return ()
    if ((program.event, program.active_zone) != ("creature.dies", "battlefield")
            or tuple(map(FrozenMap, program.effects)) != (FrozenMap(instruction()),)
            or FrozenMap(program.event_condition or {}) != FrozenMap(condition())
            or program.handlers or program.target_schema is not None or program.cost_schema is not None
            or program.trigger_limit is not None or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, REVEAL_UNTIL_MECHANIC} <= set(program.coverage)):
        raise ValueError("Equipped death reveal needs the original attached death subscription")
    return payload_dependencies(program.effects[0])


def bind(host, item, effect):
    context = item.context
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    required = program_dependencies(program) if program is not None else ()
    if (not required or not host.semantic_program_is_current_trusted(program)
            or not set(required) <= set(program.capability_dependencies) or FrozenMap(effect) != FrozenMap(instruction())
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or context.get("currently_resolving") is not True or context.get("event") != "creature.dies"
            or (context.get("from"), context.get("to")) != ("battlefield", "graveyard")
            or "creature" not in context.get("types", ()) or not context.get("attachments")
            or type(context.get("card_object_identity")) is not str or not context["card_object_identity"]
            or item.targets):
        raise ValueError("Equipped death reveal lost its original committed departure")
    return {**instruction(player=item.controller), "subtypes": list(canonical_creature_types(context.get("subtypes")))}


def bound_subtypes(effect, *, player):
    subtypes = canonical_creature_types(effect.get("subtypes"))
    if (type(effect.get("schema_version")) is not int
            or FrozenMap(effect) != FrozenMap({**instruction(player=player), "subtypes": list(subtypes)})):
        raise ValueError("Equipped death reveal lost its sealed creature types")
    return subtypes
