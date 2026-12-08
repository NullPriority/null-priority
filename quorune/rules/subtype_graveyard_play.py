from __future__ import annotations

"""Play one preannounced subtype-qualified card from its controller's graveyard."""

from ..creature_subtypes import canonical_creature_subtype
from ..native_rules import native
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import contains_nested_key


FIELD = "own_graveyard_play_subtype"
CAPABILITY = "casting.resolution.targeted_own_graveyard_subtype_play"
TEMPLATE = "targeted-own-graveyard-subtype-free-play-v1"
MECHANIC = "fixed-subtype-targeted-graveyard-play"
DEPENDENCIES = (CAPABILITY, "casting.resolution.targeted_graveyard", "target.revalidate_resolution")


def subtype_graveyard_play_effect(subtype):
    return {"op": "cast_targeted_graveyard_spell", "player": "$controller", "card": "$target.0",
            "owner_relation": "you", "exile_on_graveyard": False, FIELD: subtype}


def subtype_graveyard_play_schema(subtype):
    return {"zones": ["graveyard"], "categories": ["card"], "owner_relation": "you",
            "subtypes_any": [subtype], "count": 1}


def validate_subtype_graveyard_play(effect, *, resolved=False):
    if (not native.graveyard_subtype_play_effect_shape(effect, FIELD, resolved)
            or canonical_creature_subtype(effect[FIELD]) != effect[FIELD]):
        raise ValueError("A graveyard subtype play requires the exact owner, target and subtype projection")


def subtype_play_node_dependencies(effects, schema):
    if len(effects) != 1 or FIELD not in effects[0]:
        return ()
    validate_subtype_graveyard_play(effects[0])
    if (type((schema or {}).get("count")) is not int
            or FrozenMap(schema) != FrozenMap(subtype_graveyard_play_schema(effects[0][FIELD]))):
        raise ValueError("The graveyard play changed its exact public subtype target")
    return DEPENDENCIES


def subtype_play_program_dependencies(program):
    if CAPABILITY not in program.capability_dependencies and not contains_nested_key((program.effects, program.handlers), FIELD):
        return ()
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    if ((program.event, program.active_zone) != ("activate", "battlefield")
            or not subtype_play_node_dependencies(program.effects, program.target_schema)
            or program.event_condition is not None or program.trigger_limit is not None or program.requires_arbiter
            or len(program.handlers) != 1 or program.provenance.get("template_id") != TEMPLATE):
        raise ValueError("The subtype play requires its original registered battlefield activation")
    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (ability.builtin_semantic_key != program.key or ability.mana_ability
            or FrozenMap(activated_ability_cost(ability)) != FrozenMap(program.cost_schema or {})):
        raise ValueError("The original subtype play activation price changed")
    return DEPENDENCIES
