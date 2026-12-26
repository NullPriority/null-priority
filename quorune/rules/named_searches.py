"""Close the named search and every original preceding result separately."""

from ..named_search_model import (
    BASIC_OR_NAMED_CAPABILITY, NAMED_SELECTION_VERSIONS,
    NAMED_ZONE_SEARCH_CAPABILITY, NAMED_ZONE_SEARCH_MECHANIC, NAMED_ZONE_SEARCH_OPERATION,
    decode_named_zone_search, decode_named_zone_selection,
)
from .rdup_5_common import is_closed_node_capabilities_program


def named_zone_search_instruction_capabilities(effect):
    if effect.get("op") == "search":
        spec, _zones = decode_named_zone_selection(effect)
    else:
        spec = decode_named_zone_search(effect)
    required = (NAMED_ZONE_SEARCH_CAPABILITY, "library.search.restriction.static",
                "variant.commander.zone_return", "zone.change.destination_replacement")
    if not spec.basic_land:
        return required
    return (*required, BASIC_OR_NAMED_CAPABILITY, "trigger.subscription.fixed_multi_event",
            "trigger.event.normalized_public_action", "trigger.event.normalized_zone_change",
            "trigger.placement.apnap", "library.search.basic_land_after_shuffle_untap")


def named_zone_search_minimum(host, seat, effect, options):
    """CR 701.23b's Splinter example: a public match cannot be hidden failure."""
    from ..library_search_model import SACRIFICE_BOUND_CREATURE_SEARCH_VERSION

    if effect.get("schema_version") == SACRIFICE_BOUND_CREATURE_SEARCH_VERSION:
        zones = sacrifice_bound_creature_search_zones(effect)
    else:
        _spec, zones = decode_named_zone_selection(named_selection_descriptor(effect))
    from .library_search_rules import public_graveyard_search_minimum

    return public_graveyard_search_minimum(host, seat, zones, options)


def named_zone_search_node_capabilities(*, effects, target_schema, mechanic_ids):
    if (NAMED_ZONE_SEARCH_MECHANIC not in mechanic_ids or not 1 <= len(effects) <= 8
            or sum(effect.get("op") == NAMED_ZONE_SEARCH_OPERATION for effect in effects) != 1
            or effects[-1].get("op") != NAMED_ZONE_SEARCH_OPERATION):
        return ()
    try:
        owners = set(named_zone_search_instruction_capabilities(effects[-1]))
    except (TypeError, ValueError, KeyError):
        return ()
    if BASIC_OR_NAMED_CAPABILITY in owners and (
        len(effects) != 1 or "fixed-typed-event-effect-trigger" not in mechanic_ids
    ):
        return ()
    if len(effects) == 1:
        return tuple(sorted(owners)) if target_schema is None else ()
    from .capabilities import capability_dependencies_for_node
    prefix = capability_dependencies_for_node(effects=effects[:-1], target_schema=target_schema,
        mechanic_ids=tuple(m for m in mechanic_ids if m != NAMED_ZONE_SEARCH_MECHANIC))
    return tuple(sorted(owners | set(prefix))) if prefix else ()


def basic_or_named_program_dependencies(program):
    """The union belongs to a mandatory self entry or attack with no prefix or target."""
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from .event_subscriptions import FixedEventSubscription, FixedEventSubscriptionSet

    if (len(program.effects) != 1 or program.target_schema is not None or program.cost_schema is not None
            or program.handlers or program.trigger_limit is not None or program.event != "permanent.enter"
            or program.active_zone != "battlefield"
            or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, "fixed_multi_event_subscription"} <= set(program.coverage)):
        raise ValueError("A basic land or named card search requires its original untargeted trigger")
    source = {"field": "card", "op": "eq", "value": "$source.ref"}
    expected = FixedEventSubscriptionSet(tuple(
        FixedEventSubscription(event, source) for event in ("permanent.enter", "creature.attacks")
    ))
    if FixedEventSubscriptionSet.from_condition(program.event_condition) != expected:
        raise ValueError("A basic land or named card search requires both original self subscriptions")
    effect, = program.effects
    if not decode_named_zone_search(effect).basic_land:
        raise ValueError("A basic land or named card search lost its union")
    return named_zone_search_instruction_capabilities(effect)


_NAMED_WINDOW = "_named_search_window"


def named_selection_descriptor(effect):
    from ..named_search_model import BASIC_OR_NAMED_SELECTION_VERSION

    if effect.get("schema_version") == BASIC_OR_NAMED_SELECTION_VERSION:
        return {key: value for key, value in effect.items() if key != _NAMED_WINDOW}
    return effect


def _named_window(host, actor, zones):
    """Bind exactly the inspected windows, preserving order and each incarnation."""
    from .library_search_rules import library_search_object_ids
    from .library_selection import LibrarySelectionObjectIdentity

    result = {}
    for zone in zones:
        cards = (host.state.cards[oid] for oid in library_search_object_ids(host, actor, zone))
        result[zone] = [
            LibrarySelectionObjectIdentity(card.object_id, card.logical_object_id, card.ref).to_dict()
            for card in cards
        ]
    return result


def require_resolving_named_union(host, item, effect, *, resuming):
    """A secondary search selection cannot replace the original trigger or its name."""
    from collections.abc import Mapping

    from ..errors import GameRuleError
    from ..named_search_model import BASIC_OR_NAMED_SELECTION_VERSION
    from ..replacement.immutable import FrozenMap

    program = host.semantics.get(item.semantic_key) if getattr(item, "semantic_key", None) else None
    if effect.get("schema_version") != BASIC_OR_NAMED_SELECTION_VERSION and (
        program is None or BASIC_OR_NAMED_CAPABILITY not in program.capability_dependencies
    ):
        return effect
    try:
        spec, zones = decode_named_zone_selection(named_selection_descriptor(effect))
        if (not spec.basic_land or item.kind != "triggered_ability" or item.targets
                or item.context.get("currently_resolving") is not True or program is None
                or BASIC_OR_NAMED_CAPABILITY not in program.capability_dependencies
                or not host.semantic_program_is_current_trusted(program)
                or not is_closed_named_zone_search_program(program)
                or decode_named_zone_search(program.effects[0]) != spec):
            raise ValueError("The selected zones require their original resolving named search")
        window = _named_window(host, item.controller, zones)
        if resuming:
            saved = effect.get(_NAMED_WINDOW)
            if not isinstance(saved, Mapping):
                raise ValueError("The original private search window is missing")
            if FrozenMap(saved) != FrozenMap(window):
                raise ValueError("A searched zone or card identity changed")
            return effect
        if _NAMED_WINDOW in effect:
            raise ValueError("A fresh search cannot supply a prior private window")
        return {**effect, _NAMED_WINDOW: window}
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc


def is_closed_named_zone_search_program(program):
    if BASIC_OR_NAMED_CAPABILITY in program.capability_dependencies:
        from .rdup_5_common import is_closed_native_program

        return is_closed_native_program(basic_or_named_program_dependencies, program)
    return is_closed_node_capabilities_program(named_zone_search_node_capabilities, program)



SACRIFICE_BOUND_CREATURE_SEARCH_CAPABILITY = "library.search.creature_bound_by_committed_sacrifices"
SACRIFICE_BOUND_CREATURE_RECIPE_FIELD = "creature_search_from_committed_sacrifices"
_SACRIFICE_SEARCH_ZONES = {"library": ("library",), "graveyard": ("graveyard",), "both": ("library", "graveyard")}


def sacrifice_bound_creature_search_recipe(*, actor="$controller"):
    return {"op": "search", "player": actor, SACRIFICE_BOUND_CREATURE_RECIPE_FIELD: 1}


def validate_sacrifice_bound_creature_search_recipe(value, *, actor="$controller"):
    if (value != sacrifice_bound_creature_search_recipe(actor=actor)
            or type(value.get(SACRIFICE_BOUND_CREATURE_RECIPE_FIELD)) is not int):
        raise ValueError("The committed sacrifice recipe must preserve the original creature search")


def sacrifice_bound_creature_search_instruction(zones, count):
    from ..library_search_model import SACRIFICE_BOUND_CREATURE_SEARCH_VERSION

    if type(count) is not int or count < 0 or zones not in _SACRIFICE_SEARCH_ZONES.values():
        raise ValueError("The sacrifice search needs its exact zone choice and committed amount")
    return {
        "op": "search", "schema_version": SACRIFICE_BOUND_CREATURE_SEARCH_VERSION, "zone": list(zones),
        "selector": {"types": ["creature"], "mana_value": {"maximum": count}},
        "count": {"minimum": 1, "maximum": 1}, "destination": "battlefield",
        "reveal": False, "shuffle_after": "library" in zones,
    }


def sacrifice_bound_creature_search_zones(effect):
    from collections.abc import Mapping

    from ..replacement.immutable import FrozenMap

    zones = effect.get("zone")
    selector = effect.get("selector")
    bound = selector.get("mana_value") if isinstance(selector, Mapping) else None
    raw_count = effect.get("count")
    if (not isinstance(zones, (list, tuple)) or not isinstance(bound, Mapping)
            or not isinstance(raw_count, Mapping) or type(effect.get("schema_version")) is not int
            or effect.get("reveal") is not False or type(effect.get("shuffle_after")) is not bool
            or type(raw_count.get("minimum")) is not int or type(raw_count.get("maximum")) is not int):
        raise ValueError("The committed sacrifice search descriptor is malformed")
    expected = sacrifice_bound_creature_search_instruction(tuple(zones), bound.get("maximum"))
    if FrozenMap(effect) != FrozenMap(expected):
        raise ValueError("The committed sacrifice search changed its full result")
    return tuple(zones)


def has_public_zone_search_minimum(effect):
    from ..library_search_model import SACRIFICE_BOUND_CREATURE_SEARCH_VERSION

    return effect.get("schema_version") in (*NAMED_SELECTION_VERSIONS, SACRIFICE_BOUND_CREATURE_SEARCH_VERSION)


def committed_sacrifice_creature_search_choice(host, actor, count):
    from .library_search_rules import library_search_constraint

    if actor not in host.active_seats:
        raise ValueError("A committed sacrifice search requires its original resolving controller")
    allowed = ("graveyard",) if library_search_constraint(host, actor).prohibited else ("library", "graveyard", "both")
    options = [{"id": choice, "label": "Library and graveyard" if choice == "both" else choice.title()}
               for choice in allowed]
    return {"op": "choose_option", "player": actor, "prompt": "Choose where to search for a creature card.",
            "options": options, "then_by_choice": {
                choice: [sacrifice_bound_creature_search_instruction(_SACRIFICE_SEARCH_ZONES[choice], count)]
                for choice in allowed
            }}
