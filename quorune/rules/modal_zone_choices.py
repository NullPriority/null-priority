"""Exact resolution choices inside independently validated spell modes."""

from ..replacement.immutable import FrozenMap
from . import hand_graveyard_land_entry as lands
from . import graveyard_return_choices as returns

_RETURN = {"op": returns.OPERATION, "player": "$target.0", "opponent_hand_return": "target_creature_card"}
_LAND = {**lands.CHOICE, "tapped": True}
_PLAYER = {"zones": ["player"], "categories": ["player"], "player_relation": "any", "count": 1}
_RETURN_DEPS = (returns.CAPABILITY, "card.return.own_graveyard_to_owner_hand", "target.revalidate_resolution")
_LAND_DEPS = (lands.CAPABILITY, "zone.change.destination_replacement")
_CHOICES = {
    "target player returns a creature card from their graveyard to their hand.": (
        "target-player-own-creature-return-v1", (_RETURN,), _PLAYER, (returns.MECHANIC, "cr-115-targets")),
    "you may put a land card from your hand or graveyard onto the battlefield tapped.": (
        "optional-owned-tapped-land-v1", (_LAND,), None, (lands.MECHANIC,)),
}


def modal_zone_choice(text):
    return _CHOICES.get(" ".join(text.casefold().split()))


def uses_modal_zone_choice(effects):
    return any(row.get("op") == lands.OPERATION and "tapped" in row
               or row.get("op") == returns.OPERATION and row.get("opponent_hand_return") == "target_creature_card"
               for row in effects)


def modal_zone_dependencies(*, effects, target_schema, mechanic_ids):
    if len(effects) != 1:
        return ()
    for _, (expected,), schema, mechanics in _CHOICES.values():
        if (FrozenMap(effects[0]) == FrozenMap(expected)
                and tuple(mechanic_ids) == mechanics
                and (target_schema is None) == (schema is None)
                and FrozenMap(target_schema or {}) == FrozenMap(schema or {})):
            if expected is _LAND:
                return _LAND_DEPS if effects[0].get("tapped") is True and type(effects[0].get("schema_version")) is int else ()
            return _RETURN_DEPS if type(target_schema.get("count")) is int else ()
    return ()


def target_return_dependencies(program, value):
    from ..pawprint_modes import REPEATABLE_MODE_FIELD, REPEATABLE_MODE_CAPABILITY
    from .modal_node_capabilities import modal_schema_runtime_dependencies

    schema = program.target_schema or {}
    if (program.effects or program.handlers or (program.event, program.active_zone) != ("resolve", "stack")
            or REPEATABLE_MODE_FIELD not in (program.cost_schema or {})
            or FrozenMap(value) != FrozenMap(_RETURN)
            or not any(tuple(map(FrozenMap, mode.get("effects", ()))) == (FrozenMap(_RETURN),)
                       for mode in schema.get("modes", {}).values())
            or not set(_RETURN_DEPS) <= set(modal_schema_runtime_dependencies(schema))):
        raise ValueError("Targeted creature return requires an authenticated repeatable spell mode")
    return (*_RETURN_DEPS, REPEATABLE_MODE_CAPABILITY)
