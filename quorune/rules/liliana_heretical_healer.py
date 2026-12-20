from __future__ import annotations

"""Closed rules owners for Liliana, Heretical Healer // Liliana, Defiant Necromancer."""

from collections.abc import Mapping

from ..effect_contracts import REANIMATE_OPERATION
from ..linked_exile_return_model import (
    LINKED_EXILE_RETURN_MECHANIC,
    LINKED_EXILE_RETURN_OPERATION,
    LINKED_TRANSFORMED_OWNER_RETURN_VERSION,
    LinkedExileReturnSpec,
)
from ..replacement.immutable import FrozenMap, thaw_value


# --- Front face n2: another nontoken creature dies -> exile, return transformed under owner's control, create 2/2 black Zombie ---
LILIANA_FRONT_CAPABILITY = "trigger.linked_exile.transformed_source_token"
LILIANA_FRONT_MECHANIC = "liliana-transformed-source-token"
LILIANA_FRONT_TEMPLATE = "death-transformed-owner-return-zombie-token-v1"
LILIANA_FRONT_BINDING = "blink:liliana-heretical-healer"

# --- Back face n2: -X -> return target nonlegendary creature card with MV X from your graveyard to the battlefield ---
LILIANA_MINUS_X_CAPABILITY = "target.mana_value.loyalty_x_nonlegendary_graveyard_creature"
LILIANA_MINUS_X_MECHANIC = "loyalty-x-nonlegendary-graveyard-reanimate"
LILIANA_MINUS_X_TEMPLATE = "loyalty-x-nonlegendary-creature-reanimate-v1"
LILIANA_MINUS_X_SCHEMA_FIELD = "loyalty_x_mana_value_equal"

# --- Back face n3: -8 emblem -> Whenever a creature dies, return it under your control at next end step ---
LILIANA_EMBLEM_CAPABILITY = "zone.return.emblem_creature_death_next_end_step"
LILIANA_EMBLEM_MECHANIC = "emblem-creature-death-delayed-return"
LILIANA_EMBLEM_TEMPLATE = "emblem-creature-death-delayed-return-v38"
LILIANA_EMBLEM_VERSION = 38


def _zombie_token_effect() -> dict[str, object]:
    from ..compiler.token_templates import fixed_token_creation_effect_template

    compiled = fixed_token_creation_effect_template("Create a 2/2 black Zombie creature token.")
    if compiled is None:
        raise ValueError("Unable to compile 2/2 black Zombie creature token")
    _tpl, effects, _schema, _mechs = compiled.compiled()
    if len(effects) != 1:
        raise ValueError("Unable to compile 2/2 black Zombie creature token")
    return thaw_value(effects[0])


def liliana_front_condition() -> dict[str, object]:
    return {
        "all": [
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": "card", "op": "ne", "value": "$source.ref"},
            {"field": "token", "op": "eq", "value": False},
        ]
    }


def liliana_front_effects() -> tuple[dict[str, object], ...]:
    spec = LinkedExileReturnSpec(
        timing="immediate",
        controller="owner",
        transformed=True,
        schema_version=LINKED_TRANSFORMED_OWNER_RETURN_VERSION,
    ).to_dict()
    link = {
        "op": LINKED_EXILE_RETURN_OPERATION,
        "binding_id": LILIANA_FRONT_BINDING,
        "spec": spec,
    }
    return (
        {**link, "phase": "exile", "cards": "$source.zone_object"},
        {**link, "phase": "return"},
        _zombie_token_effect(),
    )


def liliana_front_dependencies(effects: object, target_schema: object) -> tuple[str, ...]:
    if (
        target_schema is not None
        or not isinstance(effects, (list, tuple))
        or len(effects) != 3
        or thaw_value(effects) != thaw_value(liliana_front_effects())
    ):
        return ()
    return (
        LILIANA_FRONT_CAPABILITY,
        "zone.linked_exile_return.fixed",
        "zone.linked_exile_return.transformed_source",
        "token.creation.fixed_definition",
        "zone.change.destination_replacement",
        "trigger.event.normalized_zone_change",
        "trigger.effect.fixed_event",
        "trigger.placement.apnap",
    )


def liliana_front_result(binding, body: str, *, card_name: str):
    if (
        binding.event.value != "creature.dies"
        or binding.active_zone != "battlefield"
        or FrozenMap(binding.event_condition or {}) != FrozenMap(liliana_front_condition())
    ):
        return None
    normalized = " ".join(body.strip().casefold().replace("’", "'").split())
    name_cf = card_name.casefold().replace("’", "'")
    expected = (
        f"exile {name_cf}, then return her to the battlefield transformed under her owner's control. "
        "if you do, create a 2/2 black zombie creature token."
    )
    if normalized != expected:
        return None
    return (
        LILIANA_FRONT_TEMPLATE,
        liliana_front_effects(),
        None,
        (
            LILIANA_FRONT_MECHANIC,
            LINKED_EXILE_RETURN_MECHANIC,
            "cr-111-tokens",
        ),
    )


def liliana_front_program_dependencies(program: object) -> tuple[str, ...]:
    effects = getattr(program, "effects", ())
    if not any(
        isinstance(e, Mapping) and e.get("binding_id") == LILIANA_FRONT_BINDING
        for e in effects
    ):
        return ()
    deps = liliana_front_dependencies(effects, getattr(program, "target_schema", None))
    if (
        not deps
        or getattr(program, "event", None) != "creature.dies"
        or getattr(program, "active_zone", None) != "battlefield"
        or FrozenMap(getattr(program, "event_condition", None) or {}) != FrozenMap(liliana_front_condition())
    ):
        raise ValueError("Liliana transform trigger lost its exact death condition or token result")
    return deps


def bind_liliana_front(host, item, effect: Mapping[str, object]):
    if effect.get("binding_id") != LILIANA_FRONT_BINDING:
        return effect
    program = host.semantics.get(item.semantic_key)
    source = host.state.cards.get(item.source_object_id)
    if (
        item.kind != "triggered_ability"
        or item.context.get("currently_resolving") is not True
        or item.targets
        or program is None
        or not host.semantic_program_is_current_trusted(program)
        or not liliana_front_program_dependencies(program)
    ):
        raise ValueError("Liliana transform lost its original resolving trigger")
    if effect["phase"] == "return":
        return effect if LILIANA_FRONT_BINDING in item.context.get("linked_exile_returns", {}) else None
    if (
        source is None
        or source.zone != "battlefield"
        or source.phased_out
        or source.logical_object_id != item.context.get("source_logical_object_id")
    ):
        return None
    return effect


def liliana_minus_x_target_schema() -> dict[str, object]:
    return {
        "zones": ["graveyard"],
        "categories": ["card"],
        "owner_relation": "you",
        "types_any": ["creature"],
        "supertypes_none": ["legendary"],
        "count": 1,
        LILIANA_MINUS_X_SCHEMA_FIELD: 1,
    }


def liliana_minus_x_effect() -> dict[str, object]:
    return {
        "op": REANIMATE_OPERATION,
        "card": "$target.0",
        "controller": "$controller",
        "tapped": False,
    }


def liliana_minus_x_template(ability, text: str):
    if (
        not ability.loyalty_x
        or ability.zones != ("battlefield",)
        or ability.mana_ability
        or ability.sorcery_speed
    ):
        return None
    normalized = " ".join(text.strip().casefold().split())
    if normalized != "return target nonlegendary creature card with mana value x from your graveyard to the battlefield.":
        return None
    return (
        LILIANA_MINUS_X_TEMPLATE,
        (liliana_minus_x_effect(),),
        liliana_minus_x_target_schema(),
        (LILIANA_MINUS_X_MECHANIC, "cr-115-targets"),
    )


def liliana_minus_x_dependencies(effects: object, target_schema: object) -> tuple[str, ...]:
    if (
        not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not isinstance(target_schema, Mapping)
        or FrozenMap(effects[0]) != FrozenMap(liliana_minus_x_effect())
        or FrozenMap(target_schema) != FrozenMap(liliana_minus_x_target_schema())
    ):
        return ()
    return (
        LILIANA_MINUS_X_CAPABILITY,
        "activation.loyalty.announced_x",
        "zone.change.destination_replacement",
        "target.revalidate_resolution",
    )


def liliana_minus_x_program_dependencies(program: object) -> tuple[str, ...]:
    schema = getattr(program, "target_schema", None)
    if not isinstance(schema, Mapping) or LILIANA_MINUS_X_SCHEMA_FIELD not in schema:
        return ()
    deps = liliana_minus_x_dependencies(getattr(program, "effects", ()), schema)
    if not deps or getattr(program, "event", None) != "activate" or getattr(program, "active_zone", None) != "battlefield":
        raise ValueError("Liliana -X requires its exact loyalty-X graveyard reanimation shape")
    return deps


def liliana_emblem_child_effect() -> dict[str, object]:
    from .death_battlefield_return import DEATH_BATTLEFIELD_ARRIVALS

    return {
        "op": REANIMATE_OPERATION,
        "schema_version": LILIANA_EMBLEM_VERSION,
        "phase": "schedule",
        DEATH_BATTLEFIELD_ARRIVALS: "$context." + DEATH_BATTLEFIELD_ARRIVALS,
        "controller": "$controller",
    }


def liliana_emblem_dependencies() -> tuple[str, ...]:
    return (
        LILIANA_EMBLEM_CAPABILITY,
        "trigger.delayed.fixed_object_action",
        "trigger.effect.fixed_event",
        "trigger.event.normalized_zone_change",
        "trigger.placement.apnap",
        "zone.change.destination_replacement",
    )


def liliana_emblem_event_condition() -> dict[str, object]:
    return {"field": "types", "op": "contains_any", "value": ["creature"]}


def liliana_emblem_program_dependencies(program: object) -> tuple[str, ...]:
    effects = getattr(program, "effects", ())
    if not any(
        isinstance(e, Mapping)
        and e.get("op") == REANIMATE_OPERATION
        and e.get("schema_version") == LILIANA_EMBLEM_VERSION
        for e in effects
    ):
        return ()
    if (
        len(effects) != 1
        or FrozenMap(effects[0]) != FrozenMap(liliana_emblem_child_effect())
        or getattr(program, "event", None) != "creature.dies"
        or getattr(program, "active_zone", None) != "command"
        or FrozenMap(getattr(program, "event_condition", None) or {}) != FrozenMap(liliana_emblem_event_condition())
        or getattr(program, "target_schema", None) is not None
    ):
        raise ValueError("Liliana emblem requires its exact command-zone creature-death return trigger")
    return liliana_emblem_dependencies()


__all__ = [
    "LILIANA_EMBLEM_CAPABILITY",
    "LILIANA_EMBLEM_MECHANIC",
    "LILIANA_EMBLEM_TEMPLATE",
    "LILIANA_EMBLEM_VERSION",
    "LILIANA_FRONT_BINDING",
    "LILIANA_FRONT_CAPABILITY",
    "LILIANA_FRONT_MECHANIC",
    "LILIANA_FRONT_TEMPLATE",
    "LILIANA_MINUS_X_CAPABILITY",
    "LILIANA_MINUS_X_MECHANIC",
    "LILIANA_MINUS_X_SCHEMA_FIELD",
    "LILIANA_MINUS_X_TEMPLATE",
    "bind_liliana_front",
    "liliana_emblem_child_effect",
    "liliana_emblem_dependencies",
    "liliana_emblem_event_condition",
    "liliana_emblem_program_dependencies",
    "liliana_front_condition",
    "liliana_front_dependencies",
    "liliana_front_effects",
    "liliana_front_program_dependencies",
    "liliana_front_result",
    "liliana_minus_x_dependencies",
    "liliana_minus_x_effect",
    "liliana_minus_x_program_dependencies",
    "liliana_minus_x_target_schema",
    "liliana_minus_x_template",
]
