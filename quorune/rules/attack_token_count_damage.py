"""An attack first creates fixed creature tokens, then counts their subtype for damage."""

from collections.abc import Mapping

from ..characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec
from ..creature_subtypes import canonical_creature_subtype
from ..object_predicate import ObjectQuerySpec
from ..query_effect_amount_model import PUBLIC_QUERY_AMOUNT_CAPABILITY, PublicQueryAmountSpec
from ..replacement.immutable import FrozenMap, thaw_value
from .damage_capability_shapes import fixed_damage_node_capabilities
from .qualified_entry_effects import entry_subtype_damage_target_schema
from .token_creation_capability_shapes import fixed_token_creation_node_capabilities


CAPABILITY = "resolution.effect.attack_token_creation_subtype_damage"
MECHANIC = "attack-token-creation-subtype-damage"
TEMPLATE = "attack-token-creation-subtype-damage-v1"
ATTACK_CONDITION = {"field": "card", "op": "eq", "value": "$source.ref"}
DAMAGE_MECHANICS = ("cr-120-damage", "cr-115-targets")


def token_subtype(effect):
    from ..characteristic_evaluation import type_parts

    characteristics = effect.get("characteristics")
    if effect.get("op") != "create_token" or not isinstance(characteristics, Mapping):
        return None
    types, subtypes, _ = type_parts(characteristics.get("type_line") or "")
    if "creature" not in types or len(subtypes) != 1:
        return None
    subtype, = subtypes
    return canonical_creature_subtype(subtype)


def token_component_capabilities(effect, mechanics):
    characteristics = effect.get("characteristics")
    if not isinstance(characteristics, Mapping):
        return ()
    keywords = {
        value.split()[0].casefold() if value.startswith(("Toxic ", "Bushido ")) else value.casefold()
        for value in characteristics.get("keywords", ()) if isinstance(value, str)
    }
    component_mechanics = {"cr-111-tokens", "fixed-named-token", *keywords}.intersection(mechanics)
    return fixed_token_creation_node_capabilities(
        effects=(effect,), target_schema=None, mechanic_ids=component_mechanics,
    )


def result_effect(subtype):
    quantity = CharacteristicQuantitySpec(
        scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
        query=ObjectQuerySpec(zones=("battlefield",), subtypes_all=(subtype,)),
    )
    return {
        "op": "damage", "source": "$source", "target": "$target.0",
        "amount": PublicQueryAmountSpec(quantity).to_dict(),
    }


def node_capabilities(*, effects, target_schema, mechanic_ids):
    if (MECHANIC not in mechanic_ids or len(effects) != 2
            or not isinstance(target_schema, Mapping) or type(target_schema.get("count")) is not int
            or thaw_value(target_schema) != entry_subtype_damage_target_schema()):
        return ()
    tokens, damage = effects
    subtype = token_subtype(tokens)
    if subtype is None or FrozenMap(damage) != FrozenMap(result_effect(subtype)):
        return ()
    creation = token_component_capabilities(tokens, mechanic_ids)
    fixed_damage = fixed_damage_node_capabilities(
        effects=({**damage, "amount": 1},), target_schema=target_schema, mechanic_ids=DAMAGE_MECHANICS,
    )
    if not creation or not fixed_damage:
        return ()
    return (CAPABILITY, PUBLIC_QUERY_AMOUNT_CAPABILITY, "target.revalidate_resolution", *creation, *fixed_damage)


def program_dependencies(program):
    if (program.provenance.get("template_id") != TEMPLATE and CAPABILITY not in program.capability_dependencies
            and MECHANIC not in program.coverage):
        return ()
    required = node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if (not required or (program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or thaw_value(program.event_condition) != ATTACK_CONDITION or program.handlers
            or program.cost_schema is not None):
        raise ValueError("Token-count damage requires the complete fixed result of the original attack")
    return required
