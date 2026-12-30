"""Exact source-bound V4 Scry and basic-land search transforms."""

from .context import PackError, is_positive_u16, is_version_one


_SURVEIL_CAPABILITY = "library.surveil.fixed_controller"
_MILL_CAPABILITY = "zone.mill.fixed"
_EXPLORE_SCOPE_VALUES = frozenset((
    "controlled_creatures", "controlled_permanents", "all_creatures", "all_permanents",
))
_BASIC_LAND_SELECTOR = {"supertypes": ["basic"], "types": ["land"]}
_SPLIT_EVENTS = {
    ("resolve", "stack"),
    ("activate", "battlefield"),
    ("permanent.enter.self", "battlefield"),
    ("creature.attacks", "battlefield"),
}
_ACTION_EVENTS = _SPLIT_EVENTS | {("creature.dies.self", "battlefield")}


def _fixed_basic_tapped_search(effect):
    if set(effect) != {
        "op", "count", "destination", "enters_tapped_override", "selector", "shuffle_after", "zone",
    }:
        return False
    count = effect["count"]
    return (isinstance(count, dict) and set(count) == {"minimum", "maximum"}
            and all(is_version_one(value) for value in count.values())
            and effect["selector"] == {"supertypes": ["basic"], "types": ["land"]}
            and effect["zone"] == "library" and effect["destination"] == "battlefield"
            and effect["enters_tapped_override"] is True and effect["shuffle_after"] is True)


def _fixed_basic_hand_search(effect):
    if set(effect) != {
        "op", "count", "destination", "reveal", "selector", "shuffle_after", "zone",
    }:
        return False
    count = effect["count"]
    return (isinstance(count, dict) and set(count) == {"minimum", "maximum"}
            and all(is_version_one(value) for value in count.values())
            and effect["selector"] == {"supertypes": ["basic"], "types": ["land"]}
            and effect["zone"] == "library" and effect["destination"] == "hand"
            and effect["reveal"] is True and effect["shuffle_after"] is True)


def _resolving_body(context):
    ability = context.current_ability
    if ability is None:
        raise PackError("library instruction has no checked source body")
    if ability.event == "resolve" and ability.active_zone == "stack":
        return ability
    if ability.event == "activate" and ability.active_zone == "battlefield":
        # Actions checks the linked played ability, cost and stack resolution.
        return ability
    raise PackError("library instruction has no represented spell or activated source frame")


def lower(context, effect, targets):
    """The single instruction producer passes the already-lowered targets."""
    if context is None or context.schema_version < 4:
        return None
    op = effect.get("op")
    if op == "scry":
        _resolving_body(context)
        if (set(effect) != {"op", "player", "count"} or effect["player"] != "$controller"
                or not is_positive_u16(effect["count"])):
            raise PackError("Scry requires the checked controller's fixed positive top count")
        # A Scry following an admitted targeted effect still belongs to the
        # parent program. It does not acquire a new target or a new payer.
        return {"op": "library", "instruction": {"kind": "scry", "count": effect["count"]}}
    if op == "search":
        _resolving_body(context)
        if targets:
            raise PackError("search needs the exact controller-owned one-basic-land tapped-shuffle branch")
        if _fixed_basic_tapped_search(effect):
            return {"op": "library", "instruction": {
                "kind": "search_basic_land", "destination": "battlefield_tapped",
            }}
        if context.schema_version >= 6 and _fixed_basic_hand_search(effect):
            return {"op": "library", "instruction": {
                "kind": "search_basic_land", "destination": "hand_revealed",
            }}
        raise PackError("search needs the exact controller-owned one-basic-land tapped-shuffle branch")
    return None


def _is_player_target_list(targets):
    if targets == ["player"]:
        return True
    if len(targets) == 1 and isinstance(targets[0], dict):
        return "player" in targets[0]
    return False


def _is_creature_target_list(targets):
    if targets == ["creature"]:
        return True
    if len(targets) == 1 and isinstance(targets[0], dict):
        predicate = (targets[0].get("object") or {}).get("predicate")
        if isinstance(predicate, dict) and predicate.get("zones") == ["battlefield"]:
            return ("creature" in predicate.get("types_all", ())
                    or predicate.get("types_any") == ["creature"])
    return False


def _checked_action_body(context, *, events):
    ability = context.current_ability
    if ability is None or (ability.event, ability.active_zone) not in events:
        raise PackError("library instruction has no checked source frame")
    return ability


_positive_u16 = is_positive_u16


def _plain_selector(value):
    from quorune.replacement.immutable import thaw_value

    raw = thaw_value(value)
    if isinstance(raw, dict):
        return {k: _plain_selector(v) for k, v in raw.items()}
    if isinstance(raw, (list, tuple)):
        return [_plain_selector(v) for v in raw]
    return raw


def _land_selector_wire(selector):
    selector = _plain_selector(selector)
    if selector == _BASIC_LAND_SELECTOR:
        return "basic"
    if (isinstance(selector, dict) and set(selector) == {"types", "subtypes_any"}
            and selector["types"] == ["land"]
            and isinstance(selector["subtypes_any"], list)
            and len(selector["subtypes_any"]) == 1
            and selector["subtypes_any"][0] in ("plains", "island", "swamp", "mountain", "forest", "gate")):
        return selector["subtypes_any"][0]
    if (isinstance(selector, dict) and set(selector) == {"alternatives"}
            and isinstance(selector["alternatives"], list)
            and selector["alternatives"] == [
                {"supertypes": ["basic"], "types": ["land"]},
                {"subtypes_any": ["gate"], "types": ["land"]},
            ]):
        return "basic_or_gate"
    raise PackError("land search selector is outside the closed native vocabulary")


def lower_surveil(context, effect, targets):
    """Fail-closed helper for fixed, optional, and targeted Surveil.

    Pending parent wiring: scripts/native_pack/instructions.py / library.lower.
    """
    if (context is None or context.schema_version < 4 or not isinstance(effect, dict)
            or effect.get("op") != "surveil"):
        return None
    ability = _checked_action_body(context, events=_ACTION_EVENTS)
    if _SURVEIL_CAPABILITY not in ability.capability_dependencies:
        raise PackError("Surveil lacks library.surveil.fixed_controller capability")
    count = effect.get("count")
    if not _positive_u16(count):
        raise PackError("Surveil requires a fixed positive top count")
    if effect == {"op": "surveil", "player": "$controller", "count": count} and not targets:
        return {"op": "library", "instruction": {"kind": "surveil", "count": count}}
    if (effect == {"op": "surveil", "player": "$controller", "count": count, "optional": True}
            and effect["optional"] is True and not targets):
        return {"op": "optional_controlled", "optional": {
            "actor": "controller",
            "body": [{"op": "library", "instruction": {"kind": "surveil", "count": count}}],
        }}
    if effect == {"op": "surveil", "player": "$target.0", "count": count} and _is_player_target_list(targets):
        return {"op": "library", "instruction": {"kind": "surveil_player", "target": 0, "count": count}}
    raise PackError("Surveil shape or target binding is outside the closed contract")


def lower_mill(context, effect, targets):
    """Fail-closed helper for fixed controller, targeted, and scoped Mill.

    Pending parent wiring: scripts/native_pack/instructions.py / library.lower.
    """
    if (context is None or context.schema_version < 4 or not isinstance(effect, dict)
            or effect.get("op") != "mill"):
        return None
    ability = _checked_action_body(context, events=_ACTION_EVENTS)
    if _MILL_CAPABILITY not in ability.capability_dependencies:
        raise PackError("Mill lacks zone.mill.fixed capability")
    count = effect.get("count")
    if not _positive_u16(count):
        raise PackError("Mill requires a fixed positive card count")
    if effect == {"op": "mill", "player": "$controller", "count": count} and not targets:
        return {"op": "library", "instruction": {"kind": "mill", "player": "controller", "count": count}}
    if effect == {"op": "mill", "player": "$target.0", "count": count} and _is_player_target_list(targets):
        return {"op": "library", "instruction": {"kind": "mill", "player": {"target": 0}, "count": count}}
    scope = effect.get("scope")
    if (scope in ("all_active_players", "controller_opponents")
            and effect == {"op": "mill", "scope": scope, "count": count}
            and not targets):
        return {"op": "library", "instruction": {"kind": "mill", "scope": scope, "count": count}}
    raise PackError("Mill shape or target binding is outside the closed contract")


def lower_explore(context, effect, targets):
    """Fail-closed helper for source, targeted, and simultaneous Explore.

    Pending parent wiring: scripts/native_pack/instructions.py / library.lower.
    """
    if (context is None or context.schema_version < 4 or not isinstance(effect, dict)
            or effect.get("op") != "explore"):
        return None
    _checked_action_body(context, events=_ACTION_EVENTS)
    if (effect == {"op": "explore", "player": "$source.controller", "card": "$source"}
            and not targets):
        return {"op": "library", "instruction": {"kind": "explore", "subject": "source"}}
    if (effect == {"op": "explore", "player": "$target.controller.0", "card": "$target.0"}
            and _is_creature_target_list(targets)):
        return {"op": "library", "instruction": {"kind": "explore", "subject": {"target": 0}}}
    scope = effect.get("scope")
    if (scope in _EXPLORE_SCOPE_VALUES
            and effect == {"op": "explore", "scope": scope, "simultaneous": True, "order": "apnap"}
            and effect["simultaneous"] is True
            and not targets):
        return {"op": "library", "instruction": {"kind": "explore_set", "scope": scope}}
    raise PackError("Explore shape or target binding is outside the closed contract")


def lower_basic_land_search_to_hand(context, effect, targets):
    """Fail-closed helper for Bushwhack basic-land search into hand.

    Pending parent wiring: scripts/native_pack/instructions.py / private_sequence.py.
    """
    if (context is None or context.schema_version < 4 or not isinstance(effect, dict)
            or effect.get("op") != "search"
            or effect.get("destination") != "hand"
            or "allocation" in effect):
        return None
    _checked_action_body(context, events=_SPLIT_EVENTS)
    if targets:
        raise PackError("basic-land search to hand does not accept targets")
    if effect.get("schema_version") == 2:
        from quorune.library_search_model import (
            FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID,
            FixedCountedLibrarySearchTemplate,
        )

        ability = context.current_ability
        if FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID not in ability.capability_dependencies:
            raise PackError("basic-land search to hand lacks its counted-search capability")
        try:
            spec = FixedCountedLibrarySearchTemplate.from_effect(effect)
        except (TypeError, ValueError, KeyError) as error:
            raise PackError(f"basic-land search to hand rejected: {error}") from error
        if (_plain_selector(spec.selector) != _BASIC_LAND_SELECTOR
                or spec.count != 1 or spec.optional_count or spec.destination != "hand"
                or not spec.reveal or spec.enters_tapped):
            raise PackError("basic-land search to hand requires one mandatory revealed basic land")
        return {"op": "library", "instruction": {
            "kind": "selection",
            "selection": {"kind": "search_land", "search": {"selector": "basic", "placement": "hand"}},
        }}
    expected = {
        "op": "search", "zone": "library", "count": {"minimum": 1, "maximum": 1},
        "selector": _BASIC_LAND_SELECTOR, "destination": "hand", "reveal": True, "shuffle_after": True,
    }
    if (effect != expected or effect["reveal"] is not True or effect["shuffle_after"] is not True
            or any(type(value) is not int for value in effect["count"].values())):
        raise PackError("basic-land search to hand requires its exact revealed single-land shape")
    if context.schema_version >= 6:
        return lower(context, effect, targets)
    return {"op": "library", "instruction": {
        "kind": "selection",
        "selection": {"kind": "search_land", "search": {"selector": "basic", "placement": "hand"}},
    }}


def lower_land_search_split_destination(context, effect, targets):
    """Fail-closed helper for split/multi/conditional basic-land searches.

    Covers Roiling Regrowth, Harrow, Springbloom Druid, Fabled Passage,
    Blighted Woodland, Circuitous Route, Grow from the Ashes, and
    SearchAllocationSpec split destinations (e.g. Cultivate).
    Pending parent wiring: scripts/native_pack/instructions.py / private_sequence.py.
    """
    from quorune.library_search_model import (
        CONDITIONAL_UNTAP_SEARCH_CAPABILITY,
        CONDITIONAL_UNTAP_SEARCH_VERSION,
        FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID,
        FixedCountedLibrarySearchTemplate,
    )
    from quorune.search_allocation_model import SEARCH_ALLOCATION_CAPABILITY, SearchAllocationSpec

    if (context is None or context.schema_version < 5 or not isinstance(effect, dict)
            or effect.get("op") != "search"):
        return None
    version = effect.get("schema_version")
    if "allocation" not in effect and version not in (2, 3, CONDITIONAL_UNTAP_SEARCH_VERSION):
        return None
    ability = _checked_action_body(context, events=_SPLIT_EVENTS)
    if targets:
        raise PackError("land search split destination does not accept targets")
    capabilities = set(ability.capability_dependencies)

    if "allocation" in effect:
        try:
            spec = SearchAllocationSpec.from_effect(effect)
        except (TypeError, ValueError, KeyError) as error:
            raise PackError(f"split land search allocation rejected: {error}") from error
        if not set(spec.capabilities()) <= capabilities or SEARCH_ALLOCATION_CAPABILITY not in capabilities:
            raise PackError("split land search lacks its required closed capabilities")
        selector = _land_selector_wire(dict(spec.search.selector))
        return {"op": "library", "instruction": {"kind": "selection", "selection": {
            "kind": "search_land_split",
            "search": {
                "selector": selector,
                "count": {"min": 0 if spec.search.optional_count else spec.search.count, "max": spec.search.count},
                "first_count": spec.first_count,
                "first_destination": spec.first_destination,
                "first_tapped": spec.first_tapped,
                "remainder_destination": spec.remainder_destination,
                "reveal": spec.search.reveal,
            },
        }}}

    if FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID not in capabilities:
        raise PackError("counted land search lacks its required closed capability")
    try:
        spec = FixedCountedLibrarySearchTemplate.from_effect(effect)
    except (TypeError, ValueError, KeyError) as error:
        raise PackError(f"counted land search rejected: {error}") from error
    if spec.destination != "battlefield" or spec.reveal or spec.count not in (1, 2):
        raise PackError("counted land search requires one or two unrevealed battlefield lands")
    selector = _land_selector_wire(dict(spec.selector))
    if version == CONDITIONAL_UNTAP_SEARCH_VERSION:
        if (CONDITIONAL_UNTAP_SEARCH_CAPABILITY not in capabilities
                or selector != "basic" or spec.count != 1 or spec.optional_count
                or not spec.enters_tapped or spec.post_shuffle_untap_minimum_lands is None):
            raise PackError("conditional-untap land search lacks its exact threshold or capability")
        return {"op": "library", "instruction": {"kind": "selection", "selection": {
            "kind": "search_land",
            "search": {
                "selector": "basic",
                "placement": "battlefield_tapped_untap_if_lands_at_least",
                "minimum_lands": spec.post_shuffle_untap_minimum_lands,
            },
        }}}
    return {"op": "library", "instruction": {"kind": "selection", "selection": {
        "kind": "search_land",
        "search": {
            "selector": selector,
            "count": {"min": 0 if spec.optional_count else spec.count, "max": spec.count},
            "placement": "battlefield_tapped" if spec.enters_tapped else "battlefield",
        },
    }}}
