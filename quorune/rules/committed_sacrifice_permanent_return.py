"""One simultaneous creature sacrifice per player and an optional return."""

from collections.abc import Mapping
from ..native_rules import native
native_grouped_return_commit_version = native.native_grouped_return_commit_version

from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap, thaw_value
from .different_name_graveyard_return import PERMANENT_TYPES


CAPABILITY = "zone.reanimate.after_each_player_creature_sacrifice"
HAND_CAPABILITY = "zone.return.hand_after_each_player_creature_or_planeswalker_sacrifice"
HAND_DOMAIN = "each_player_creature_or_planeswalker"
HAND_COMMIT_VERSION = 7
HAND_CHOICE_VERSION = 10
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
HAND_TEMPLATE = "each-player-creature-or-planeswalker-sacrifice-then-own-permanent-hand-return-v1"
HAND_RECIPE = FrozenMap({**RETURN_RECIPE, "selection": {**RETURN_RECIPE["selection"], "schema_version": HAND_CHOICE_VERSION}})
CREATURE_OR_PLANESWALKER = ObjectQuerySpec(zones=("battlefield",), types_any=("creature", "planeswalker"))
GROUPED_RETURN_COMMIT_VERSIONS = frozenset({COMMIT_VERSION, HAND_COMMIT_VERSION})
GROUPED_RETURN_CHOICE_VERSIONS = frozenset({CHOICE_VERSION, HAND_CHOICE_VERSION})
CREATURE = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))


def is_permanent_return_recipe(value):
    return (isinstance(value, Mapping) and value.get("op") == RETURN_OPERATION
            and isinstance(value.get("selection"), Mapping)
            and type(value["selection"].get("schema_version")) is int
            and value["selection"].get("schema_version") in GROUPED_RETURN_CHOICE_VERSIONS)


def validate_permanent_return_recipe(value, *, actor):
    version = value["selection"]["schema_version"]
    expected = HAND_RECIPE if version == HAND_CHOICE_VERSION else RETURN_RECIPE
    if actor != value.get("player") or FrozenMap({**value, "player": "$controller"}) != expected:
        raise ValueError("The sacrifice must retain its exact optional permanent return")
    return expected


def grouped_return_commit_version(followup):
    validated = validate_permanent_return_recipe(followup, actor=followup.get("player"))
    return native_grouped_return_commit_version(validated["selection"]["schema_version"])


def sacrifice_then_permanent_return_effect(*, actor="$controller", to_hand=False):
    from .any_number_sacrifice import ANY_NUMBER_SACRIFICE_FIELD

    recipe = HAND_RECIPE if to_hand else RETURN_RECIPE
    predicate = CREATURE_OR_PLANESWALKER if to_hand else CREATURE
    return {
        "op": "choose_cards_apnap", "actor": actor, "players": "all", "zone": "battlefield",
        "predicate": predicate.to_dict(), "count": 1, "then": "sacrifice",
        "prompt": ("Choose a creature or planeswalker you control to sacrifice." if to_hand
                   else "Choose a creature you control to sacrifice."),
        ANY_NUMBER_SACRIFICE_FIELD: {
            "schema_version": grouped_return_commit_version(recipe), "domain": HAND_DOMAIN if to_hand else DOMAIN,
            "followup": {**thaw_value(recipe), "player": actor},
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


def committed_permanent_return(host, origin, excluded, *, choice_version=CHOICE_VERSION):
    from .committed_quantity_followups import CommittedQuantityFollowup
    from .counted_sacrifice_tokens import committed_sacrifice_count

    if type(choice_version) is not int or choice_version not in GROUPED_RETURN_CHOICE_VERSIONS:
        raise ValueError("Unknown grouped sacrifice return destination")
    recipe = HAND_RECIPE if choice_version == HAND_CHOICE_VERSION else RETURN_RECIPE
    if origin is None or not committed_sacrifice_count(host, (origin,)):
        return CommittedQuantityFollowup(())
    return CommittedQuantityFollowup((FrozenMap({
        **recipe,
        "selection": {**recipe["selection"], "excluded_object_ids": excluded},
    }),))
