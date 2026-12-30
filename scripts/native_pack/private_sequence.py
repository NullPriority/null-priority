"""Exact private choice operands for the shared ordered instruction producer."""

from quorune.object_predicate import ObjectQuerySpec

from .context import PackError, is_exact_int


_BASIC = {"supertypes": ["basic"], "types": ["land"]}
_PREFIX_ORDER = {"op": "order_library_top", "player": "$controller", "count": 3}
_SHUFFLE = {"op": "shuffle_controller_library", "player": "$controller"}
_DRAW_ONE = {"op": "draw", "player": "$controller", "count": 1, "private": True}
_DRAW_TWO = {**_DRAW_ONE, "count": 2}


def _controller_body(context, *, events):
    ability = context.current_ability
    if ability is None or (ability.event, ability.active_zone) not in events:
        raise PackError("private instruction needs its exact resolving controller frame")
    return ability


def _library(instruction):
    return {"op": "library", "instruction": instruction}


def _library_selection(selection):
    return _library({"kind": "selection", "selection": selection})


def _discard(effect, targets):
    fields = {"actor", "count", "hidden", "op", "players", "predicate", "prompt", "then", "zone"}
    if (targets or set(effect) != fields or effect["actor"] != "$controller"
            or effect["players"] != ["$controller"] or effect["zone"] != "hand"
            or effect["hidden"] is not True or effect["then"] != "discard"
            or not isinstance(effect["prompt"], str) or type(effect["count"]) is not int
            or effect["count"] not in (1, 2)
            or effect["predicate"] != ObjectQuerySpec(zones=("hand",)).to_dict()):
        raise PackError("discard needs the exact private one-player hand selection and positive count")
    return {"op": "select_from_hand", "instruction": {"kind": "discard", "count": effect["count"]}}


def _ordered_top(context, effect, targets):
    ability = _controller_body(context, events={("resolve", "stack")})
    expected = [_PREFIX_ORDER, {"op": "offer_optional_effect", "player": "$controller", "effects": [_SHUFFLE]}, _DRAW_ONE]
    if (targets or list(ability.effects) != expected or effect != _PREFIX_ORDER
            or type(effect["count"]) is not int or context.current_instruction_index != 0):
        raise PackError("top library order lacks the checked three-card sequence and following draw")
    return _library_selection({"kind": "order_top", "count": 3})


def _top_to_hand(context, effect, targets):
    _controller_body(context, events={("resolve", "stack")})
    look = effect.get("look_count")
    if type(look) is not int or look not in ((2, 3) if context.schema_version >= 6 else (2,)):
        raise PackError("top selection has no represented actual observed count")
    expected = {
        "op": "fixed_library_selection", "player": "$controller", "look_count": look,
        "minimum": 1, "maximum": 1, "predicate_groups": [], "selection_policy": "fixed_any",
        "remainder_destination": "library_bottom", "remainder_order": "chosen",
        "public_reveal": False, "selected_reveal": False,
    }
    if (targets or effect != expected or any(type(effect[key]) is not int
            for key in ("look_count", "minimum", "maximum"))
            or effect["public_reveal"] is not False or effect["selected_reveal"] is not False):
        raise PackError("top selection needs its exact private one-to-hand and remainder-bottom policy")
    return _library_selection({"kind": "top_to_hand", "look": look})


def _land_search(context, effect, targets):
    _controller_body(context, events={
        ("resolve", "stack"), ("activate", "battlefield"),
        ("permanent.enter.self", "battlefield"), ("creature.attacks", "battlefield"),
    })
    if targets or effect.get("zone") != "library" or effect.get("shuffle_after") is not True:
        raise PackError("land search needs its own hidden library, no target and an actual shuffle")
    common = {"op", "zone", "count", "selector", "destination", "shuffle_after"}
    count = effect.get("count")
    if (not isinstance(count, dict) or set(count) != {"maximum", "minimum"}
            or any(type(value) is not int for value in count.values())):
        raise PackError("land search has no exact authored bounds")
    selector = effect.get("selector")
    if (set(effect) == common | {"enters_tapped_override"}
            and selector == _BASIC and count == {"maximum": 1, "minimum": 1}
            and effect["destination"] == "battlefield" and effect["enters_tapped_override"] is True):
        # Existing SearchBasicLand remains the accepted historical wire.
        return _library({"kind": "search_basic_land", "destination": "battlefield_tapped"})
    if (context.schema_version >= 6 and set(effect) == common | {"reveal"}
            and selector == _BASIC and count == {"maximum": 1, "minimum": 1}
            and effect["destination"] == "hand" and effect["reveal"] is True):
        # Delegate Slice 3D Bushwhack mode 1 handoff to library.lower.
        from .library import lower as lower_library

        return lower_library(context, effect, targets)
    if (set(effect) == common and count == {"maximum": 1, "minimum": 1}
            and effect["destination"] == "battlefield" and isinstance(selector, dict)
            and set(selector) == {"types", "subtypes_any"} and selector["types"] == ["land"]
            and selector["subtypes_any"] in (["forest"], ["plains"])):
        return _library_selection({"kind": "search_land", "search": {
            "selector": selector["subtypes_any"][0], "placement": "battlefield",
        }})
    if (set(effect) == common | {"allocation", "reveal", "schema_version", "shuffle_before_placement"}
            and selector == _BASIC and count == {"maximum": 2, "minimum": 0}
            and effect["destination"] == "hand" and effect["reveal"] is True
            and is_exact_int(effect["schema_version"], 5)
            and effect["shuffle_before_placement"] is False and isinstance(effect["allocation"], dict)
            and effect["allocation"] == {"first_count": 1, "first_destination": "battlefield",
                                         "first_tapped": True, "remainder_destination": "hand"}
            and is_exact_int(effect["allocation"]["first_count"], 1)
            and effect["allocation"]["first_tapped"] is True):
        return _library_selection({"kind": "search_land", "search": {
            "selector": "basic", "placement": "first_tapped_second_to_hand",
        }})
    raise PackError("land search selector, split destination, reveal or shuffle timing is unsupported")


def _may(context, effect, targets):
    children = effect.get("effects")
    if not isinstance(children, list) or not children or any(not isinstance(child, dict) for child in children):
        return None
    supported = (
        len(children) == 1 and children[0].get("op") in (
            "search", "shuffle_controller_library", "return_graveyard_card_to_owner_hand", "damage")
        or len(children) == 2 and children[0] == _DRAW_TWO
           and children[1].get("op") == "choose_cards_apnap" and children[1].get("count") == 1
    )
    if not supported:
        return None
    if set(effect) != {"op", "player", "effects"} or effect["player"] != "$controller":
        raise PackError("optional private result needs the checked controller and no extra payer")
    if children[0].get("op") == "damage":
        ability = _controller_body(context, events={("creature.dies.self", "battlefield")})
        if (len(children) != 1 or targets != ["any_target"]
                or children[0] != {"op": "damage", "source": "$source", "target": "$target.0", "amount": 1}
                or type(children[0]["amount"]) is not int
                or "effect.choice.optional_fixed" not in ability.capability_dependencies):
            raise PackError("optional damage needs its exact dying-source occurrence and one target")
    from .instructions import lower as lower_instruction

    body = []
    for slot, child in enumerate(children):
        lowered = lower_instruction(context.for_child("optional", slot), child, targets)
        if lowered is None:
            raise PackError("optional private branch contains an unrepresented authored child")
        body.append(lowered)
    return {"op": "optional_controlled", "optional": {"actor": "controller", "body": body}}


def lower(context, effect, targets):
    """Called only by the version-appropriate shared instruction ingress."""
    if context is None or not isinstance(effect, dict):
        return None
    operation = effect.get("op")
    if operation == "order_library_top":
        return _ordered_top(context, effect, targets)
    if operation == "fixed_library_selection":
        return _top_to_hand(context, effect, targets)
    if operation == "search":
        return _land_search(context, effect, targets)
    if operation == "shuffle_controller_library":
        ability = _controller_body(context, events={("resolve", "stack")})
        if (targets or effect != _SHUFFLE or context.current_instruction_index != 1
                or len(ability.effects) != 3 or ability.effects[0] != _PREFIX_ORDER
                or ability.effects[1] != {"op": "offer_optional_effect", "player": "$controller", "effects": [_SHUFFLE]}
                or ability.effects[2] != _DRAW_ONE):
            raise PackError("optional shuffle lost the checked top-order and draw body")
        return _library({"kind": "shuffle"})
    if operation == "choose_cards_apnap":
        return _discard(effect, targets)
    if operation == "put_card_from_hand":
        accepted = {("resolve", "stack")}
        if context.schema_version >= 6:
            accepted.update({("permanent.enter.self", "battlefield"), ("activate", "battlefield")})
        _controller_body(context, events=accepted)
        query = ObjectQuerySpec(zones=("hand",), types_all=("land",)).to_dict()
        tapped = effect.get("tapped")
        if (targets or type(tapped) is not bool or tapped and context.schema_version < 6
                or effect != {"op": operation, "player": "$controller", "query": query, "tapped": tapped}):
            raise PackError("private hand placement needs the controller's eligible land and exact entry")
        return {"op": "select_from_hand", "instruction": {"kind": "put_land_tapped" if tapped else "put_land"}}
    if operation == "fixed_impulse_access":
        ability = _controller_body(context, events={("resolve", "stack")})
        fixed = {"op": operation, "player": "$controller", "count": 2, "duration": "until_end_of_next_turn"}
        conditional = {**fixed, "count": 3, "schema_version": 21}
        if targets or type(effect.get("count")) is not int or effect not in (fixed, conditional):
            raise PackError("play permission needs exact exile count and the controller's next turn")
        if effect == conditional:
            if (type(effect["schema_version"]) is not int
                    or "zone.impulse_access.graveyard_optional_price" not in ability.capability_dependencies):
                raise PackError("graveyard impulse permission lacks exact cast-origin price")
            return _library({"kind": "exile_top_and_permit", "count": 3, "graveyard_free": True})
        return _library({"kind": "exile_top_and_permit", "count": 2})
    if operation == "offer_optional_effect":
        return _may(context, effect, targets)
    if operation == "offer_draw":
        _controller_body(context, events={("creature.dies.self", "battlefield")})
        if (targets or effect != {"op": "offer_draw", "drawer": "$controller", "player": "$controller",
                                    "count": 1, "private": True}
                or type(effect["count"]) is not int or effect["private"] is not True):
            raise PackError("optional draw requires the exact source's private controller result")
        return {"op": "optional_controlled", "optional": {
            "actor": "controller", "body": [{"op": "draw", "amount": 1}],
        }}
    return None


def lower_private_top_land_entry(context, effect, targets):
    """Fail-closed helper for Explorer's Scope and matching private top-land triggers.

    Accepts the resolving controller frame including ``("creature.attacks", "battlefield")``
    (compare ``put_card_from_hand`` above, which only admits resolve/enter/activate).
    Pending parent wiring: scripts/native_pack/instructions.py or private_sequence.lower.
    """
    from quorune.library_battlefield_model import (
        PRIVATE_TOP_LAND_ENTRY_VERSION,
        PRIVATE_TOP_LAND_OPTIONAL_BOTTOM_VERSION,
        PRIVATE_TOP_LAND_OR_GOBLIN_VERSION,
        PRIVATE_TOP_LAND_OR_HAND_VERSION,
        PRIVATE_TOP_LAND_VERSIONS,
        library_battlefield_payload_dependencies,
        validate_private_top_land_entry,
    )

    if (context is None or context.schema_version < 6 or not isinstance(effect, dict)
            or effect.get("op") != "fixed_library_selection"
            or effect.get("schema_version") not in PRIVATE_TOP_LAND_VERSIONS):
        return None
    ability = _controller_body(context, events={
        ("creature.attacks", "battlefield"),
        ("permanent.enter.self", "battlefield"),
        ("resolve", "stack"),
        ("activate", "battlefield"),
    })
    if targets:
        raise PackError("private top-land entry does not accept targets")
    try:
        validate_private_top_land_entry(effect)
        required = set(library_battlefield_payload_dependencies(effect))
    except (TypeError, ValueError, KeyError) as error:
        raise PackError(f"private top-land entry rejected: {error}") from error
    if not required <= set(ability.capability_dependencies):
        raise PackError("private top-land entry lacks its required closed capabilities")
    version = effect["schema_version"]
    if version == PRIVATE_TOP_LAND_ENTRY_VERSION:
        remainder = "keep_top"
    elif version == PRIVATE_TOP_LAND_OPTIONAL_BOTTOM_VERSION:
        remainder = "optional_bottom"
    elif version == PRIVATE_TOP_LAND_OR_HAND_VERSION:
        remainder = "hand"
    elif version == PRIVATE_TOP_LAND_OR_GOBLIN_VERSION:
        from .tokens import lower_fixed_creature_token

        lowered_token = lower_fixed_creature_token(context, effect["otherwise_token"])
        if lowered_token is None:
            raise PackError("private top-land entry lacks its closed Goblin token definition")
        return _library_selection({
            "kind": "private_top_land_tapped",
            "remainder": "goblin_token",
            "token": lowered_token["token"],
        })
    else:
        raise PackError("unsupported private top-land entry schema version")
    return _library_selection({"kind": "private_top_land_tapped", "remainder": remainder})


def lower_basic_land_search_to_hand(context, effect, targets):
    """Delegate fail-closed Bushwhack basic-land-to-hand search lowering to library.py.

    Pending parent wiring: scripts/native_pack/instructions.py or private_sequence.lower.
    """
    from .library import lower_basic_land_search_to_hand as _lower_to_hand

    return _lower_to_hand(context, effect, targets)
