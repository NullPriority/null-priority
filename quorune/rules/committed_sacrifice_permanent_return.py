"""One simultaneous creature sacrifice per player and an optional return."""

from collections.abc import Mapping

from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap, thaw_value
from .different_name_graveyard_return import PERMANENT_TYPES


CAPABILITY = "zone.reanimate.after_each_player_creature_sacrifice"
DOMAIN = "each_player_creature"
COMMIT_VERSION = 6
CHOICE_VERSION = 9
RETURN_OPERATION = "choose_own_graveyard_return"
RETURN_RECIPE = FrozenMap({
    "op": RETURN_OPERATION,
    "player": "$controller",
    "selection": {"schema_version": CHOICE_VERSION, "types_any": PERMANENT_TYPES, "excluded_object_ids": ()},
})
TEMPLATE = "each-player-creature-sacrifice-then-own-permanent-return-v1"
CREATURE = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))


def is_permanent_return_recipe(value):
    return (isinstance(value, Mapping) and value.get("op") == RETURN_OPERATION
            and isinstance(value.get("selection"), Mapping)
            and type(value["selection"].get("schema_version")) is int
            and value["selection"].get("schema_version") == CHOICE_VERSION)


def validate_permanent_return_recipe(value, *, actor):
    if actor != value.get("player") or FrozenMap({**value, "player": "$controller"}) != RETURN_RECIPE:
        raise ValueError("The sacrifice must retain its exact optional permanent return")
    return RETURN_RECIPE


def sacrifice_then_permanent_return_effect(*, actor="$controller"):
    from .any_number_sacrifice import ANY_NUMBER_SACRIFICE_FIELD

    return {
        "op": "choose_cards_apnap", "actor": actor, "players": "all", "zone": "battlefield",
        "predicate": CREATURE.to_dict(), "count": 1, "then": "sacrifice",
        "prompt": "Choose a creature you control to sacrifice.",
        ANY_NUMBER_SACRIFICE_FIELD: {
            "schema_version": COMMIT_VERSION, "domain": DOMAIN,
            "followup": {**thaw_value(RETURN_RECIPE), "player": actor},
        },
    }


def controller_sacrifice_ref(selected_refs):
    if len(selected_refs) > 1:
        raise ValueError("The resolving controller can sacrifice at most one creature")
    return selected_refs[0] if selected_refs else None


def capture_controller_sacrifice(cards, *, actor, selected_ref):
    controlled = tuple(card for card in cards if card.controller == actor)
    if len(controlled) > 1 or (controlled[0].ref if controlled else None) != selected_ref:
        raise ValueError("The returning player needs their original selected creature")
    if not controlled:
        return None, ()
    card, = controlled
    composition = card.permanent_composition
    components = tuple(component.identity.object_id for component in composition.components) if composition else ()
    excluded = tuple(dict.fromkeys((card.object_id, *components)))
    return (card.object_id, card.logical_object_id), excluded


def committed_permanent_return(host, origin, excluded):
    from .committed_quantity_followups import CommittedQuantityFollowup
    from .counted_sacrifice_tokens import committed_sacrifice_count

    if origin is None or not committed_sacrifice_count(host, (origin,)):
        return CommittedQuantityFollowup(())
    return CommittedQuantityFollowup((FrozenMap({
        **RETURN_RECIPE,
        "selection": {**RETURN_RECIPE["selection"], "excluded_object_ids": excluded},
    }),))
