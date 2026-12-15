"""A private, revealed-to-hand search with a live controlled-land ceiling."""

from ..characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec
from ..library_search_model import (
    FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID,
    FixedCountedLibrarySearchTemplate,
)
from ..object_predicate import ObjectQuerySpec
from ..query_effect_amount_model import PUBLIC_QUERY_AMOUNT_CAPABILITY, PublicQueryAmountSpec
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import contains_nested_key


CAPABILITY = "library.search.controlled_land_mana_value"
TEMPLATE = "controller-land-count-mana-value-search-v1"
FIELD = "controlled_land_mana_value_version"
_LAND_AMOUNT = PublicQueryAmountSpec(CharacteristicQuantitySpec(
    CharacteristicQuantityScope.CONTROLLER_ZONE,
    ObjectQuerySpec(zones=("battlefield",), types_all=("land",)),
))
_DEPENDENCIES = (CAPABILITY, FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, PUBLIC_QUERY_AMOUNT_CAPABILITY)


def _fixed_search(maximum):
    return FixedCountedLibrarySearchTemplate(
        1, False, FrozenMap({"mana_value": {"maximum": maximum}}), "hand", True,
    ).effect()


class ControlledLandManaValueSearch:
    def effect(self):
        return {**_fixed_search(0), FIELD: 1}

    def compiled(self):
        return TEMPLATE, (self.effect(),), None, (FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID,)


def controlled_land_mana_value_capabilities(effect, target_schema):
    if (target_schema is not None or type(effect.get(FIELD)) is not int
            or FrozenMap(effect) != FrozenMap(ControlledLandManaValueSearch().effect())
            or type(effect["selector"]["mana_value"]["maximum"]) is not int
            or type(effect["schema_version"]) is not int
            or any(type(value) is not int for value in effect["count"].values())):
        return ()
    return _DEPENDENCIES


def controlled_land_mana_value_program_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies and program.provenance.get("template_id") != TEMPLATE
            and not contains_nested_key((program.effects, program.target_schema, program.handlers), FIELD)):
        return ()
    if (len(program.effects) != 1 or (program.event, program.active_zone) != ("resolve", "stack")
            or program.cost_schema is not None or program.event_condition is not None or program.handlers
            or not controlled_land_mana_value_capabilities(program.effects[0], program.target_schema)):
        raise ValueError("The controlled-land search requires its complete untargeted resolving spell")
    return _DEPENDENCIES


def bind_controlled_land_mana_value_search(host, item, effect, *, instruction_pointer):
    from ..semantic_runtime.query_effect_amounts import resolve_public_query_amount

    if (not controlled_land_mana_value_capabilities(effect, None)
            or instruction_pointer != 0 or item.kind not in {"spell", "spell_copy"}
            or item.context.get("currently_resolving") is not True or item.targets):
        raise ValueError("The controlled-land search requires its original resolving controller")
    return _fixed_search(resolve_public_query_amount(host, _LAND_AMOUNT.to_dict(), item))
