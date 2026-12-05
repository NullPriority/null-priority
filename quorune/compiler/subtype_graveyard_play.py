"""Compile the existing resolving play owner with one exact subtype and target."""

from ..creature_subtypes import canonical_creature_subtype
from ..native_rules import native
from ..rules.subtype_graveyard_play import (
    CAPABILITY, MECHANIC, TEMPLATE, subtype_graveyard_play_effect, subtype_graveyard_play_schema,
    subtype_play_node_dependencies,
)
from ..targeted_graveyard_cast_model import GRAVEYARD_CAST_MECHANIC
from .dependency_gate import DependencyGate, explicit_capabilities_gate


def subtype_graveyard_play(ability, text):
    if ability.zones != ("battlefield",) or ability.mana_ability:
        return None
    term = native.optional_graveyard_play_subtype(text)
    subtype = canonical_creature_subtype(term.casefold()) if term is not None else None
    if subtype is None:
        return None
    return TEMPLATE, (subtype_graveyard_play_effect(subtype),), subtype_graveyard_play_schema(subtype), (
        MECHANIC, GRAVEYARD_CAST_MECHANIC, "cr-115-targets",
    )


def subtype_graveyard_play_gate(**scope):
    if MECHANIC not in scope["mechanics"]:
        return None
    try:
        required = subtype_play_node_dependencies(scope["effects"], scope["target_schema"])
    except (TypeError, ValueError, KeyError):
        required = ()
    if not required or scope["active_zone"] != "battlefield":
        return DependencyGate(blockers=(f"capability:{CAPABILITY}",))
    return explicit_capabilities_gate(required, capability_registry=scope["capability_registry"],
                                     capability_profile=scope["capability_profile"])
