"""Checked public movement, controller callbacks, and resolution prices."""

from quorune.object_predicate import ObjectQuerySpec

from .context import COLORS, PackError


_TARGET = "$target.0"
_CONTROLLER = {"index": 0, "kind": "target_controller_information", "schema_version": 1}
_MODES = {("resolve", "stack"), ("activate", "battlefield")}
_BATTLEFIELD = {"categories": ["permanent"], "count": 1, "zones": ["battlefield"]}
_FOREST = {**_BATTLEFIELD, "subtypes_any": ["forest"]}
_ARTIFACT_CREATURE = {**_BATTLEFIELD, "types_any": ["artifact", "creature"]}


def _movement_set(effect, targets, ability):
    if targets or set(effect) != {"op", "set", "source"} or effect.get("source") != "$source":
        raise PackError("public movement set lacks its exact source and independent roles")
    template = {"exclude_source": False, "schema_version": 1, "target_seat": None}
    source = ability.event, ability.active_zone
    if source == ("resolve", "stack") and effect["set"] == {
        **template, "origin": "battlefield", "destination": "hand",
        "relation_axis": "controller", "seat_relation": "any",
        "query": ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)).to_dict(),
    }:
        return {"op": "move_public_zone_set", "selection": "battlefield_creatures_to_hand"}
    if source == ("activate", "battlefield") and effect["set"] == {
        **template, "origin": "graveyard", "destination": "exile",
        "relation_axis": "owner", "seat_relation": "opponents",
        "query": ObjectQuerySpec(zones=("graveyard",)).to_dict(),
    }:
        return {"op": "move_public_zone_set", "selection": "opponents_graveyards_to_exile"}
    raise PackError("public movement set uses an unrepresented zone, predicate or owner relation")


def _affected_search(effect):
    search = {
        "op": "search", "searching_player": _CONTROLLER, "zone": "library", "shuffle_after": True,
        "count": {"minimum": 1, "maximum": 1}, "destination": "battlefield",
        "enters_tapped_override": True, "selector": {"types": ["land"], "supertypes": ["basic"]},
    }
    if effect != {"op": "offer_optional_effect", "player": _CONTROLLER, "effects": [search]}:
        return False
    return type(effect["player"]["index"]) is int and type(effect["player"]["schema_version"]) is int and (
        type(effect["effects"][0]["searching_player"]["index"]) is int
        and type(effect["effects"][0]["searching_player"]["schema_version"]) is int
        and effect["effects"][0]["enters_tapped_override"] is True
        and effect["effects"][0]["shuffle_after"] is True
        and all(type(value) is int for value in effect["effects"][0]["count"].values())
    )


def lower(context, effect, targets):
    if context is None or context.schema_version < 6:
        return None
    ability = context.current_ability
    if ability is None:
        return None
    op = effect.get("op")
    source = ability.event, ability.active_zone
    scope = ability.target_schema
    if op == "offer_optional_effect" and isinstance(effect.get("player"), dict):
        if (source == ("resolve", "stack") and scope == {**_BATTLEFIELD, "types_any": ["creature"]}
                and len(targets) == 1 and list(ability.effects) == [{"op": "exile_permanent", "card": _TARGET}, effect]
                and context.current_instruction_index == 1 and _affected_search(effect)
                and "resolution.target_controller_information" in ability.capability_dependencies):
            return {"op": "optional_controlled", "optional": {
                "actor": {"target_controller": {"slot": 0}},
                "body": [{"op": "library", "instruction": {"kind": "search_target_controller_basic", "slot": 0}}],
            }}
    if op == "reveal_controller_library_top_for_placement":
        if (source != ("permanent.enter.self", "battlefield") or targets
                or effect != {"op": op, "schema_version": 2, "player": "$controller", "required_type": "land",
                              "entry_optional": False, "fallback": "hand"}
                or type(effect["schema_version"]) is not int or effect["entry_optional"] is not False):
            raise PackError("public top placement requires its exact controller, land admission and hand alternative")
        return {"op": "library", "instruction": {"kind": "reveal_land_or_hand"}}
    if op == "move_public_zone_set":
        return _movement_set(effect, targets, ability)
    if op == "untap":
        if (source != ("activate", "battlefield") or len(targets) != 1
                or effect != {"op": "untap", "card": _TARGET} or scope != _FOREST):
            return None
        return {"op": "untap_target", "target": 0}
    if op == "grant_cast_permission" and "additional_land_plays" in effect:
        if (source != ("resolve", "stack") or targets or effect != {
                "op": "grant_cast_permission", "additional_land_plays": 1, "player": "$controller",
                "schema_version": 1}
                or type(effect["schema_version"]) is not int or type(effect["additional_land_plays"]) is not int
                or "land.play.additional.turn_duration" not in ability.capability_dependencies):
            raise PackError("land play permission lacks its exact controller and turn-duration authority")
        return {"op": "additional_land_play"}
    if op == "counter_unless_pay":
        if (source != ("resolve", "stack") or len(targets) != 1
                or not isinstance(targets[0], dict) or "stack_spell" not in targets[0]
                or set(effect) != {"op", "cost", "player", "schema_version", "stack"}
                or effect.get("player") != "$target.current_controller.0" or effect.get("stack") != _TARGET
                or type(effect["schema_version"]) is not int or effect["schema_version"] != 2):
            raise PackError("conditional counter must quote the exact targeted spell's controller")
        price = effect["cost"]
        if (not isinstance(price, dict) or set(price) != {*COLORS, "GENERIC"}
                or any(type(amount) is not int or not 0 <= amount < 2**16 for amount in price.values())
                or price["GENERIC"] == 0 or any(price[color] for color in COLORS)):
            raise PackError("conditional counter needs one actual positive generic price")
        return {"op": "counter_unless_paid", "target": 0,
                "price": {"generic": price["GENERIC"], "colored": [price[color] for color in COLORS]}}
    if op == "exile_public_graveyard_card" and source == ("permanent.enter.self", "battlefield"):
        if (len(targets) != 1 or effect != {"op": op, "card": _TARGET}
                or scope != {"categories": ["card"], "count": 1,
                             "owner_relation": "any", "zones": ["graveyard"]}):
            raise PackError("triggered graveyard exile needs one exact public card")
        return {"op": "exile", "target": 0}
    if op == "exile_permanent" and source == ("resolve", "stack") and len(targets) == 1:
        if effect != {"op": op, "card": _TARGET} or context.current_instruction_index != 0:
            return None
        body = list(ability.effects)
        if len(body) == 2 and _affected_search(body[1]) and scope == {**_BATTLEFIELD, "types_any": ["creature"]}:
            return {"op": "exile", "target": 0}
        if len(body) == 1 and "permanent.exile.effect" in ability.capability_dependencies:
            return {"op": "exile", "target": 0}
        if (scope == _ARTIFACT_CREATURE and len(body) == 2 and body[1].get("op") == "create_token"
                and body[1].get("controller") == _CONTROLLER):
            return {"op": "exile", "target": 0}
    return None
