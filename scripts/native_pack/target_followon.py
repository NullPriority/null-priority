"""Closed continuations that use the affected target's controller or owner."""

from .context import COLORS, PackError


def _reference(kind):
    return {"index": 0, "kind": kind, "schema_version": 1}


_EXILE = {"op": "exile_permanent", "card": "$target.0"}
_DRAW_FOR_CONTROLLER = {
    "op": "draw", "count": 1, "player": _reference("target_controller_information"), "private": True,
}
_SHUFFLE_TARGET = {"op": "shuffle_into_library", "card": "$target.0"}
_REVEAL_FOR_OWNER = {
    "op": "target_permanent_shuffle_reveal", "schema_version": 1,
    "player": _reference("target_owner_information"),
}
_BATTLEFIELD = {"categories": ["permanent"], "count": 1, "zones": ["battlefield"]}


def lower(context, effect, targets):
    """Use checked adjacent authored roots; ordinary single-op leaves retain their owner."""
    if context is None or not isinstance(effect, dict):
        return None
    ability = context.current_ability
    if ability is None:
        return None
    operation = effect.get("op")
    source = ability.event, ability.active_zone
    if operation == "echo_upkeep":
        expected = {"op", "source", "player", "cost"}
        if (source != ("step.begin", "battlefield") or targets or set(effect) != expected
                or effect["source"] != "$source" or effect["player"] != "$controller"
                or "trigger.keyword.echo.fixed_mana" not in ability.capability_dependencies):
            raise PackError("Echo requires the exact controller upkeep and fixed printed price")
        price = effect["cost"]
        if (not isinstance(price, dict) or set(price) != {*COLORS, "GENERIC"}
                or any(type(count) is not int or not 0 <= count < 2**16 for count in price.values())
                or not any(price.values())):
            raise PackError("Echo needs one admitted positive fixed mana price")
        return {"op": "echo", "price": {"generic": price["GENERIC"], "colored": [price[color] for color in COLORS]}}
    if operation == "reanimate" and "entry_counter" in effect:
        expected = {"op": "reanimate", "card": "$target.0", "controller": "$controller",
                    "entry_counter": {"amount": 1, "counter_name": "+1/+1", "required_entry_type": "creature"},
                    "schema_version": 6, "source": "$stack", "tapped": False}
        if (source != ("resolve", "stack") or len(targets) != 1 or effect != expected
                or type(effect["schema_version"]) is not int or type(effect["entry_counter"]["amount"]) is not int
                or effect["tapped"] is not False
                or ability.target_schema != {"categories": ["card"], "count": 1, "owner_relation": "you",
                                             "mana_value_max": 3, "types_any": ["artifact", "creature"], "zones": ["graveyard"]}
                or "zone.reanimate.conditional_entry_counters" not in ability.capability_dependencies):
            raise PackError("reanimation entry counter lacks its exact selected result and creature condition")
        return {"op": "reanimate", "target": 0, "entry_counter": {
            "kind": "plus_one_plus_one", "count": 1, "required_type": "creature",
        }}
    if operation == "self_zone_move":
        if (source != ("activate", "graveyard") or targets
                or effect != {"op": "self_zone_move", "destination": "battlefield",
                              "origin": "graveyard", "source_form": "card", "tapped": True}
                or effect["tapped"] is not True
                or "zone.self_move.activated" not in ability.capability_dependencies):
            raise PackError("self reanimation needs its exact current own graveyard source and tapped entry")
        return {"op": "reanimate_source_tapped"}
    if operation == "exile_public_graveyard_card_result":
        if context.schema_version >= 6:
            from .public_zone import lower_exile_public_graveyard_card_result

            return lower_exile_public_graveyard_card_result(context, effect, targets)
        from quorune.graveyard_card_result_model import GraveyardCardCounterLifeSpec

        if (source != ("activate", "battlefield") or len(targets) != 1
                or ability.target_schema != {"categories": ["card"], "count": 1,
                                             "owner_relation": "any", "zones": ["graveyard"]}):
            raise PackError("creature result needs its checked activated public graveyard exile")
        try:
            result = GraveyardCardCounterLifeSpec.from_effect(effect)
        except ValueError as error:
            raise PackError(str(error)) from error
        if not set(result.dependencies) <= set(ability.capability_dependencies):
            raise PackError("graveyard result lacks the authored creature counter/life authority")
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
    if operation == "regenerate":
        if (context.schema_version >= 6 and source == ("activate", "battlefield")
                and not targets and ability.target_schema is None and len(ability.effects) == 1
                and effect == {"op": "regenerate", "card": "$source.zone_object"}
                and ability.provenance.get("template_id") in ("regenerate-named-source-v1", "regenerate-this-creature-v1")
                and set(ability.capability_dependencies) == {"permanent.regeneration.self_activation"}):
            return {"op": "regenerate_source"}
        if (source != ("activate", "battlefield") or targets != ["creature"]
                or effect != {"op": "regenerate", "card": "$target.0"}
                or "permanent.regeneration.fixed_effect" not in ability.capability_dependencies):
            raise PackError("regeneration requires the exact activated target creature")
        return {"op": "regenerate", "target": 0}
    if operation == "grant_declaration_restriction_until_end_of_turn":
        from .combat_restrictions import lower_grant_declaration_restriction

        lowered = lower_grant_declaration_restriction(context, effect, targets)
        if isinstance(lowered, dict) and lowered.get("subject") == "source":
            return {"op": "grant_self_declaration_restriction", "restriction": lowered["restriction"]}
        return lowered
    if source != ("resolve", "stack"):
        return None
    body = list(ability.effects)
    if body == [_EXILE, _DRAW_FOR_CONTROLLER]:
        required = {"permanent.exile.effect", "resolution.target_controller_information",
                    "target.revalidate_resolution", "zone.draw.library_to_hand"}
        if (ability.target_schema != {**_BATTLEFIELD, "types_none": ["land"]}
                or not required <= set(ability.capability_dependencies) or len(targets) != 1):
            raise PackError("affected player draw needs its exact preceding nonland permanent exile")
        actual = body[1]
        if (type(actual["count"]) is not int or actual["private"] is not True
                or any(type(actual["player"][key]) is not int for key in ("index", "schema_version"))):
            raise PackError("affected player draw expects a typed private count and target slot")
        index = context.current_instruction_index
        if index == 0 and effect == _EXILE:
            return {"op": "exile", "target": 0}
        if index == 1 and effect == _DRAW_FOR_CONTROLLER:
            return {"op": "draw_for", "amount": 1, "recipient": {"target_controller": {"slot": 0}}}
        raise PackError("affected player draw does not match its authored instruction path")
    if body == [_SHUFFLE_TARGET, _REVEAL_FOR_OWNER]:
        required = {"library.shuffle.target_permanent_then_reveal", "resolution.target_owner_information",
                    "target.revalidate_resolution", "zone.single_owner_move.fixed_destination"}
        if ability.target_schema != _BATTLEFIELD or not required <= set(ability.capability_dependencies) or len(targets) != 1:
            raise PackError("library reveal needs its exact preceding target-owner shuffle")
        actual = body[1]
        if (type(actual["schema_version"]) is not int
                or any(type(actual["player"][key]) is not int for key in ("index", "schema_version"))):
            raise PackError("library reveal requires its typed version and exact target slot")
        index = context.current_instruction_index
        if index == 0 and effect == _SHUFFLE_TARGET:
            return {"op": "shuffle_target_into_owner_library", "target": 0}
        if index == 1 and effect == _REVEAL_FOR_OWNER:
            return {"op": "reveal_library_top_for", "recipient": {"target_owner": {"slot": 0}}}
        raise PackError("library reveal does not match its authored instruction path")
    if effect.get("op") == "schedule_turn_skip":
        expected = {"op": "schedule_turn_skip", "player": "$controller",
                    "spec": {"boundary": "turn", "count": 1, "scope": "next"}}
        if (targets or body != [{"op": "draw", "player": "$controller", "count": 4, "private": True}, expected]
                or effect != expected or type(effect["spec"]["count"]) is not int
                or context.current_instruction_index != 1
                or "turn.boundary.scheduled_skip" not in ability.capability_dependencies):
            raise PackError("next turn skip needs its actual ordered controller body")
        return {"op": "skip_next_turn", "recipient": "controller"}
    if effect.get("op") == "extra_turn":
        if (body != [{"op": "extra_turn", "player": "$target.0", "source": "$source"}]
                or ability.target_schema != {"categories": ["player"], "count": 1,
                                             "player_relation": "any", "zones": ["player"]}
                or targets != ["player"] or context.current_instruction_index != 0
                or "turn.extra.fixed_after_current" not in ability.capability_dependencies):
            raise PackError("extra turn needs the sole exact announced player and fixed after-current result")
        return {"op": "extra_turn", "recipient": {"announced_target": {"slot": 0}}}
    if effect.get("op") == "target_permanent_shuffle_reveal" or (
        effect.get("op") == "draw" and isinstance(effect.get("player"), dict)
        and effect["player"].get("kind") == "target_controller_information"
    ):
        raise PackError("a target-derived library result lacks its exact preceding authored movement")
    return None
