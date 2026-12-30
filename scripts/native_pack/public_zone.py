"""Checked public movement, controller callbacks, and resolution prices."""

from quorune.object_predicate import ObjectQuerySpec

from .context import COLORS, PackError, is_exact_int, is_int_in_range, is_u16, is_version_one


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
                or not is_exact_int(effect["schema_version"], 2)):
            raise PackError("conditional counter must quote the exact targeted spell's controller")
        price = effect["cost"]
        if (not isinstance(price, dict) or set(price) != {*COLORS, "GENERIC"}
                or any(not is_u16(amount) for amount in price.values())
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


def lower_move_public_zone_set(context, effect, targets):
    """Fail-closed helper for move_public_zone_set (incl. Soul-Guide Lantern).

    Preserves the two admitted canonical selections and validates other closed
    PublicZoneMoveSetSpec shapes without emitting them from lower().
    Pending parent wiring: scripts/native_pack/instructions.py.
    """
    if context is None or context.schema_version < 6 or not isinstance(effect, dict):
        return None
    if effect.get("op") != "move_public_zone_set":
        return None
    ability = context.current_ability
    if ability is None:
        raise PackError("public movement set lacks its checked source ability")
    if set(effect) != {"op", "set", "source"} or effect.get("source") != "$source":
        raise PackError("public movement set lacks its exact source and independent roles")
    try:
        return _movement_set(effect, targets, ability)
    except PackError:
        pass
    from quorune.public_zone_moves import (
        PublicZoneDestination,
        PublicZoneMoveSetSpec,
        PublicZoneOrigin,
        PublicZoneSeatRelation,
    )

    from .predicates import lower_object_predicate

    if "zone.move.fixed_public_set" not in ability.capability_dependencies:
        raise PackError("public movement set lacks zone.move.fixed_public_set capability")
    try:
        spec = PublicZoneMoveSetSpec.from_dict(effect["set"])
    except (TypeError, ValueError, KeyError) as error:
        raise PackError(f"public movement set descriptor rejected: {error}") from error
    targeted = (
        spec.seat_relation is PublicZoneSeatRelation.TARGET_PLAYER
        or spec.same_name_target is not None
        or spec.target_refs is not None
    )
    if targeted and not targets:
        raise PackError("targeted public movement set lacks its bound targets")
    if not targeted and targets:
        raise PackError("untargeted public movement set does not accept targets")
    if spec.origin not in (PublicZoneOrigin.BATTLEFIELD, PublicZoneOrigin.GRAVEYARD):
        raise PackError("public movement set uses an unsupported origin zone")
    if spec.destination not in (
        PublicZoneDestination.EXILE,
        PublicZoneDestination.OWNER_HAND,
        PublicZoneDestination.BATTLEFIELD,
    ):
        raise PackError("public movement set uses an unsupported destination zone")
    if spec.seat_relation not in (
        PublicZoneSeatRelation.ANY,
        PublicZoneSeatRelation.ACTOR,
        PublicZoneSeatRelation.OPPONENTS,
        PublicZoneSeatRelation.TARGET_PLAYER,
    ):
        raise PackError("public movement set uses an unsupported seat relation")
    predicate = lower_object_predicate(
        spec.query.to_dict(),
        zones=[spec.origin.value],
        exclude_source=spec.exclude_source,
        schema_version=context.schema_version,
        allow_token=True,
    )
    return {
        "op": "move_public_zone_set",
        "origin": spec.origin.value,
        "destination": spec.destination.value,
        "relation_axis": spec.relation_axis.value,
        "seat_relation": spec.seat_relation.value,
        "predicate": predicate,
        "exclude_source": spec.exclude_source,
        "battlefield_controller": (
            spec.battlefield_controller.value if spec.battlefield_controller is not None else None
        ),
        "battlefield_tapped": spec.battlefield_tapped,
    }


def lower_exile_public_graveyard_card_result(context, effect, targets):
    """Fail-closed helper for exile_public_graveyard_card_result v1 and v2 (Lion Sash).

    Pending parent wiring: scripts/native_pack/instructions.py / ordered.py.
    """
    from quorune.graveyard_card_result_model import (
        GRAVEYARD_CARD_COUNTER_LIFE_OPERATION,
        GraveyardPermanentCardCounterSpec,
        graveyard_card_counter_recipe,
    )

    if context is None or context.schema_version < 6 or not isinstance(effect, dict):
        return None
    if effect.get("op") != GRAVEYARD_CARD_COUNTER_LIFE_OPERATION:
        return None
    ability = context.current_ability
    if (ability is None or (ability.event, ability.active_zone) != ("activate", "battlefield")
            or len(targets) != 1
            or ability.target_schema != {"categories": ["card"], "count": 1,
                                         "owner_relation": "any", "zones": ["graveyard"]}):
        raise PackError("graveyard card result needs its checked activated public graveyard exile")
    recipe = graveyard_card_counter_recipe(effect.get("result"))
    try:
        result = recipe.from_effect(effect)
    except (TypeError, ValueError, KeyError) as error:
        raise PackError(f"graveyard card result rejected: {error}") from error
    if not set(result.dependencies) <= set(ability.capability_dependencies):
        raise PackError("graveyard card result lacks its required closed capabilities")
    if isinstance(result, GraveyardPermanentCardCounterSpec):
        return {"op": "sequence", "body": [
            {"op": "exile", "target": 0},
            {"op": "conditional", "condition": {"prior_zone_permanent_card": {
                    "slot": 0, "origin": "graveyard",
                }},
             "then_body": [
                {"op": "add_source_counters", "kind": "plus_one_plus_one", "count": 1},
             ], "else_body": []},
        ]}
    return {"op": "sequence", "body": [
        {"op": "exile", "target": 0},
        {"op": "conditional", "condition": {"prior_zone_card_type": {
                "slot": 0, "origin": "graveyard", "card_type": "creature",
            }},
         "then_body": [
            {"op": "add_source_counters", "kind": "plus_one_plus_one", "count": 1},
            {"op": "gain_life", "amount": 1},
         ], "else_body": []},
    ]}


def lower_reanimate_targets(context, effect, targets):
    """Fail-closed helper for multi-target reanimate_targets.

    Pending parent wiring: scripts/native_pack/instructions.py / targets.py.
    """
    if context is None or context.schema_version < 6 or not isinstance(effect, dict):
        return None
    if effect.get("op") != "reanimate_targets":
        return None
    ability = context.current_ability
    expected_keys = {
        "op", "cards", "maximum_targets", "schema_version",
        "battlefield_controller", "battlefield_tapped",
    }
    if (ability is None or (ability.event, ability.active_zone) != ("resolve", "stack")
            or set(effect) != expected_keys
            or effect["cards"] != "$targets"
            or not is_version_one(effect["schema_version"])
            or not is_int_in_range(effect["maximum_targets"], 2, 6)
            or effect["battlefield_controller"] not in ("owner", "actor")
            or type(effect["battlefield_tapped"]) is not bool
            or "zone.reanimate.fixed_target_set" not in ability.capability_dependencies
            or not targets or len(targets) > effect["maximum_targets"]):
        raise PackError("reanimate_targets lacks its exact resolving spell, targets, or capability")
    return {
        "op": "reanimate_targets",
        "maximum_targets": effect["maximum_targets"],
        "controller": effect["battlefield_controller"],
        "tapped": effect["battlefield_tapped"],
    }


def lower_linked_exile_return(context, effect, targets):
    """Fail-closed helper for linked_exile_return / return_linked_exiled_objects (Mantle, Grasp).

    Pending parent wiring: scripts/native_pack/instructions.py / triggers.py.
    """
    from quorune.linked_exile_return_model import (
        CONDITIONAL_EXILE_CAPABILITY,
        LINKED_EXILE_RETURN_CAPABILITY,
        LINKED_EXILE_RETURN_OPERATION,
        LINKED_RETURN_OPERATION,
        LinkedExileReturnSpec,
        validate_linked_instruction,
    )

    if context is None or context.schema_version < 6 or not isinstance(effect, dict):
        return None
    op = effect.get("op")
    if op not in (LINKED_EXILE_RETURN_OPERATION, LINKED_RETURN_OPERATION):
        return None
    ability = context.current_ability
    if ability is None:
        raise PackError("linked exile return lacks its checked source ability")
    capabilities = set(ability.capability_dependencies)
    if op == LINKED_EXILE_RETURN_OPERATION:
        try:
            validate_linked_instruction(effect)
            spec = LinkedExileReturnSpec.from_dict(effect["spec"])
        except (TypeError, ValueError, KeyError) as error:
            raise PackError(f"linked exile return rejected: {error}") from error
        required_cap = (
            CONDITIONAL_EXILE_CAPABILITY
            if spec.timing == "source_departure"
            else LINKED_EXILE_RETURN_CAPABILITY
        )
        if required_cap not in capabilities:
            raise PackError("linked exile return lacks its required closed capability")
        if effect["phase"] == "return" and targets:
            raise PackError("linked exile return phase does not accept targets")
        result = {
            "op": "linked_exile_return",
            "phase": effect["phase"],
            "binding_id": effect["binding_id"],
            "spec": spec.to_dict(),
        }
        if effect["phase"] == "exile":
            result["cards"] = effect["cards"]
        return result
    if (set(effect) != {"op", "binding_id", "spec"}
            or type(effect["binding_id"]) is not str or not effect["binding_id"]
            or LINKED_EXILE_RETURN_CAPABILITY not in capabilities
            or targets):
        raise PackError("return_linked_exiled_objects lacks its exact binding or capability")
    try:
        spec = LinkedExileReturnSpec.from_dict(effect["spec"])
    except (TypeError, ValueError, KeyError) as error:
        raise PackError(f"return_linked_exiled_objects spec rejected: {error}") from error
    return {
        "op": "return_linked_exiled_objects",
        "binding_id": effect["binding_id"],
        "spec": spec.to_dict(),
    }
