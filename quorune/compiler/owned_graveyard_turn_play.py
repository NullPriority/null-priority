"""Compile the scoped graveyard-play and destination replacement pair."""

from . import regex_working_set as re
from ..replacement.immutable import thaw_value
from ..rules.owned_graveyard_turn_play import (
    ACTIVATED_CAPABILITY, ACTIVATED_INSTRUCTION, ACTIVATED_TEMPLATE,
    INSTRUCTION, MECHANIC, TEMPLATE, ROOM_CAST_INSTRUCTION, ROOM_CAST_TEMPLATE,
    activated_graveyard_turn_play_node_capabilities,
)


_PRINTED = re.compile(r"Until end of turn, you may play lands and cast spells from your graveyard\."
                      r" If a card would be put into your graveyard from anywhere this turn, exile that card instead\.",
                      re.IGNORECASE)


def owned_graveyard_turn_play_template(text):
    if _PRINTED.fullmatch(" ".join(text.split())) is None:
        return None
    return TEMPLATE, (thaw_value(INSTRUCTION),), None, (MECHANIC,)


_ROOM_PRINTED = re.compile(
    r"You may cast spells from your graveyard this turn, and if a card would be put into "
    r"your graveyard from anywhere this turn, exile it instead\.", re.IGNORECASE,
)


def owned_graveyard_turn_cast_door_template(binding, body):
    from .room_bindings import OWN_DOOR_VARIANT

    if (binding.variant != OWN_DOOR_VARIANT or body != binding.body
            or _ROOM_PRINTED.fullmatch(" ".join(body.split())) is None):
        return None
    return ROOM_CAST_TEMPLATE, (thaw_value(ROOM_CAST_INSTRUCTION),), None, (MECHANIC,)


def activated_owned_graveyard_turn_play_template(ability, text, *, public_timing):
    from .activated_costs import activated_ability_cost

    if public_timing is not None or ability.mana_ability or ability.sorcery_speed or ability.zones != ("battlefield",):
        return None
    if owned_graveyard_turn_play_template(text) is None:
        return None
    effects = (thaw_value(ACTIVATED_INSTRUCTION),)
    mechanics = (MECHANIC,)
    required = activated_graveyard_turn_play_node_capabilities(
        effects=effects, target_schema=None, mechanics=mechanics,
        active_zone="battlefield", cost_schema=activated_ability_cost(ability),
    )
    if not required:
        return None
    return ACTIVATED_TEMPLATE, effects, None, mechanics


def activated_owned_graveyard_turn_play_gate(**scope):
    from .dependency_gate import DependencyGate, explicit_capabilities_gate

    if not any(effect.get("op") == ACTIVATED_INSTRUCTION["op"] and effect.get("schema_version") == 3
               for effect in scope["effects"]):
        return None
    required = activated_graveyard_turn_play_node_capabilities(**{
        key: scope[key] for key in ("effects", "target_schema", "mechanics", "active_zone", "cost_schema")
    })
    if not required:
        return DependencyGate(blockers=(f"capability:{ACTIVATED_CAPABILITY}",))
    return explicit_capabilities_gate(
        required, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
    )
