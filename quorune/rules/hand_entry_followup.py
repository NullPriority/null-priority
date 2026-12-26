from __future__ import annotations

"""Versioned follow-up on one successful private hand entry."""

from collections.abc import Mapping
from dataclasses import asdict, dataclass

from .reanimation_followup import BattlefieldEntryFollowup, LandfallHandEntry
from .attacking_card_entry import (
    ATTACKING_CARD_ENTRY_CAPABILITY, ATTACKING_HAND_RETURN_VERSION, DelayedAttackingHandReturn,
    decode_hand_attacking_entry,
)


HAND_ENTRY_FOLLOWUP_CAPABILITY = "zone.move.fixed_private_hand_haste_and_sacrifice"
HAND_ENTRY_FOLLOWUP_VERSION = 2
DISTINCT_LAND_ENTRY_TEMPLATE = "private-hand-entry-distinct-land-counters-v1"
HAND_ENTRY_SUBTYPE_LIFE_VERSION = 4
HAND_ENTRY_DRAW_REPEAT_VERSION = 5
LANDFALL_HAND_ENTRY_VERSION = 7
HAND_ENTRY_DRAW_REPEAT_CAPABILITY = "zone.move.repeat_private_land_entry_draw"
HAND_ENTRY_DRAW_REPEAT_MECHANICS = ("fixed-private-hand-entry", "fixed-public-zone-move")
HAND_ENTRY_DRAW_REPEAT_DEPENDENCIES = (
    HAND_ENTRY_DRAW_REPEAT_CAPABILITY, "zone.draw.library_to_hand",
    "trigger.event.normalized_zone_change", "trigger.placement.apnap",
)
HAND_ENTRY_SUBTYPE_LIFE_CAPABILITIES = (
    "state_query.permanent.public_state_predicate",
    "life.change.effect",
)
HAND_ENTRY_FOLLOWUP_FIELDS = frozenset({"schema_version", "followup"})
VERSIONED_HAND_ENTRY_FIELDS = HAND_ENTRY_FOLLOWUP_FIELDS | {"attacking_entry"}


@dataclass(frozen=True, slots=True)
class HandEntrySubtypeLife:
    land_subtype: str
    amount: int

    def __post_init__(self) -> None:
        if self.land_subtype != "cave" or type(self.amount) is not int or not 1 <= self.amount <= 99:
            raise ValueError("Private hand entry requires a Cave and fixed positive life gain")

    @classmethod
    def from_dict(cls, value: Mapping) -> HandEntrySubtypeLife:
        if not isinstance(value, Mapping) or set(value) != {"land_subtype", "amount"}:
            raise ValueError("Private hand entry subtype follow-up has a closed field set")
        return cls(**value)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class HandEntryDrawRepeat:
    def to_dict(self) -> dict:
        return {"kind": "draw_and_repeat"}


def hand_land_entry_draw_repeat_effect(player="$controller"):
    from ..object_predicate import ObjectQuerySpec

    return {
        "op": "put_card_from_hand", "player": player,
        "query": ObjectQuerySpec(zones=("hand",), types_all=("land",)).canonical_dict(),
        "tapped": True, "schema_version": HAND_ENTRY_DRAW_REPEAT_VERSION,
        "followup": HandEntryDrawRepeat().to_dict(),
    }


def _decode_draw_repeat(effect: Mapping) -> HandEntryDrawRepeat:
    from ..replacement.immutable import FrozenMap

    expected = hand_land_entry_draw_repeat_effect()
    query_field = "hand_entry_query" if effect.get("op") == "move" else "query"
    query = effect.get(query_field)
    if (not isinstance(query, Mapping) or FrozenMap(query) != FrozenMap(expected["query"])
            or effect.get("tapped") is not True or effect.get("followup") != expected["followup"]):
        raise ValueError("The repeat requires an optional private tapped land entry and its exact draw follow-up")
    return HandEntryDrawRepeat()


def uses_committed_hand_entry_draw_repeat(effect: Mapping) -> bool:
    return effect.get("op") == "move" and "hand_entry_query" in effect and (
        effect.get("schema_version") == HAND_ENTRY_DRAW_REPEAT_VERSION
    )


def uses_committed_hand_entry_life(effect: Mapping) -> bool:
    return effect.get("op") == "move" and "hand_entry_query" in effect and (
        effect.get("schema_version") == HAND_ENTRY_SUBTYPE_LIFE_VERSION
    )


def _decode_subtype_life(effect: Mapping) -> HandEntrySubtypeLife:
    from ..object_predicate import ObjectQuerySpec
    from ..replacement.immutable import FrozenMap

    land = ObjectQuerySpec(zones=("hand",), types_all=("land",)).canonical_dict()
    query_field = "hand_entry_query" if effect.get("op") == "move" else "query"
    query = effect.get(query_field)
    if not isinstance(query, Mapping) or FrozenMap(query) != FrozenMap(land) or effect.get("tapped") is not False:
        raise ValueError("A subtype life follow-up requires an ordinary optional land entry")
    return HandEntrySubtypeLife.from_dict(effect["followup"])


def decode_hand_entry_followup(
    effect: Mapping,
) -> BattlefieldEntryFollowup | HandEntrySubtypeLife | HandEntryDrawRepeat | DelayedAttackingHandReturn | LandfallHandEntry | None:
    if decode_hand_attacking_entry(effect):
        if effect["schema_version"] == ATTACKING_HAND_RETURN_VERSION:
            return DelayedAttackingHandReturn.from_dict(effect["followup"])
        return None
    fields = HAND_ENTRY_FOLLOWUP_FIELDS.intersection(effect)
    if not fields:
        return None
    version = effect.get("schema_version")
    if fields != HAND_ENTRY_FOLLOWUP_FIELDS or type(version) is not int:
        raise ValueError("Private hand entry requires its complete versioned follow-up")
    if version == LANDFALL_HAND_ENTRY_VERSION:
        from ..object_predicate import ObjectQuerySpec
        from ..replacement.immutable import FrozenMap

        query = effect.get("hand_entry_query" if effect.get("op") == "move" else "query")
        creature = ObjectQuerySpec(zones=("hand",), types_all=("creature",)).canonical_dict()
        if (not isinstance(query, Mapping) or FrozenMap(query) != FrozenMap(creature)
                or effect.get("tapped") is not False):
            raise ValueError("Landfall hand entry requires the original untapped creature selection")
        return LandfallHandEntry.from_dict(effect["followup"])
    if version == HAND_ENTRY_SUBTYPE_LIFE_VERSION:
        return _decode_subtype_life(effect)
    if version == HAND_ENTRY_DRAW_REPEAT_VERSION:
        return _decode_draw_repeat(effect)
    if version != HAND_ENTRY_FOLLOWUP_VERSION:
        raise ValueError("Unsupported private hand entry follow-up version")
    followup = BattlefieldEntryFollowup.from_dict(effect["followup"])
    if (followup.departure, followup.end_step, followup.power_boost) != ("sacrifice", "next", 0):
        raise ValueError("Private hand entry requires a haste grant and one next-end-step sacrifice")
    return followup


def committed_hand_entry_life(host, card, *, previous_zone_counter, actor, source, followup):
    from ..replacement.immutable import FrozenMap
    from .committed_quantity_followups import CommittedQuantityFollowup

    if card is None or card.zone != "battlefield" or card.zone_change_counter != previous_zone_counter + 1:
        return CommittedQuantityFollowup(())
    effective = host._effective_card_data(card)
    types, subtypes, _supertypes = host._type_parts(str(effective.get("type_line") or ""))
    if "land" not in types or followup.land_subtype not in subtypes:
        return CommittedQuantityFollowup(())
    return CommittedQuantityFollowup((FrozenMap({
        "op": "life",
        "player": actor,
        "delta": followup.amount,
        "source": source.card_ref or source.stack_ref,
    }),))


def committed_hand_entry_draw_repeat(host, *, actor, source):
    from ..errors import GameRuleError
    from ..replacement.immutable import FrozenMap
    from .committed_quantity_followups import CommittedQuantityFollowup

    item = next((item for item in host.state.stack if item.ref == source.stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    if (item is None or item.controller != actor or item.context.get("currently_resolving") is not True
            or program is None or not is_closed_hand_land_entry_draw_repeat_program(program)):
        raise GameRuleError("The repeat requires its original resolving controller and entry trigger")
    # CR 118.12 checks the chosen payment after the movement settles, even if
    # another event replaced the chosen land's entry.
    return CommittedQuantityFollowup((
        FrozenMap({"op": "draw", "player": actor, "count": 1, "private": True}),
        FrozenMap(hand_land_entry_draw_repeat_effect(actor)),
    ))


def _hand_land_entry_draw_repeat_program_matches(program):
    from ..replacement.immutable import FrozenMap

    return (
        (program.event, program.active_zone) == ("permanent.enter.self", "battlefield")
        and program.event_condition is None and program.target_schema is None and program.cost_schema is None
        and program.trigger_limit is None and not program.handlers
        and len(program.effects) == 1
        and FrozenMap(program.effects[0]) == FrozenMap(hand_land_entry_draw_repeat_effect())
    )


def is_closed_hand_land_entry_draw_repeat_program(program):
    return (
        HAND_ENTRY_DRAW_REPEAT_CAPABILITY in program.capability_dependencies
        and _hand_land_entry_draw_repeat_program_matches(program)
        and set(HAND_ENTRY_DRAW_REPEAT_DEPENDENCIES) <= set(program.capability_dependencies)
    )


DEPARTURE_DRAW_LAND_BOUNDED_HAND_TEMPLATE = "source-departure-draw-and-land-bounded-hand-entry-v1"


def departure_draw_land_bounded_hand_effects():
    from ..hand_entry_queries import land_count_permanent_hand_query

    return (
        {"op": "draw", "player": "$controller", "count": 1, "private": True},
        {"op": "put_card_from_hand", "player": "$controller",
         "query": land_count_permanent_hand_query(), "tapped": True},
    )


def departure_draw_land_bounded_hand_runtime_dependencies(program):
    from ..hand_entry_queries import LAND_COUNT_PERMANENT_HAND_CAPABILITY, LAND_COUNT_PERMANENT_HAND_KIND
    from ..replacement.immutable import FrozenMap
    from .effect_shape_walkers import nested_effects
    from .public_zone_move_capability_shapes import fixed_private_hand_entry_node_capabilities

    marked = any(isinstance(effect.get("query"), Mapping)
                 and effect["query"].get("kind") == LAND_COUNT_PERMANENT_HAND_KIND
                 for effect in nested_effects((program.effects, getattr(program, "handlers", ()))))
    if not marked and LAND_COUNT_PERMANENT_HAND_CAPABILITY not in getattr(program, "capability_dependencies", ()):
        return ()
    expected = departure_draw_land_bounded_hand_effects()
    if ((program.event, program.active_zone) != ("permanent.leave.self", "battlefield")
            or program.event_condition is not None or program.target_schema is not None
            or program.cost_schema is not None or program.handlers
            or tuple(map(FrozenMap, program.effects)) != tuple(map(FrozenMap, expected))):
        raise ValueError("Land-bounded private hand entry requires the complete original draw and departure sequence")
    return ("zone.draw.library_to_hand", "trigger.event.normalized_zone_change", "trigger.placement.apnap",
            *fixed_private_hand_entry_node_capabilities(
                effects=(expected[1],), target_schema=None, mechanic_ids=HAND_ENTRY_DRAW_REPEAT_MECHANICS,
            ))


def distinct_land_entry_effect():
    from ..hand_entry_queries import creature_or_spacecraft_entry_query

    return {"op": "put_card_from_hand", "player": "$controller", "tapped": False,
            "query": creature_or_spacecraft_entry_query()}


def distinct_land_entry_capabilities(effects, target_schema, active_zone, cost, mechanics):
    from ..compiler.activated_costs import plain_tap_activation_price_is_closed
    from ..replacement.immutable import FrozenMap
    from .public_zone_move_capability_shapes import fixed_private_hand_entry_node_capabilities

    if (active_zone != "battlefield" or target_schema is not None or len(effects) != 1
            or FrozenMap(effects[0]) != FrozenMap(distinct_land_entry_effect())
            or not isinstance(cost, Mapping) or cost.get("text") != "{6}, {T}"
            or not isinstance(cost.get("mana"), Mapping)):
        return ()
    amount = cost["mana"].get("GENERIC")
    if type(amount) is not int or amount != 6 or not plain_tap_activation_price_is_closed(
        {**cost, "text": "{T}", "mana": {**cost["mana"], "GENERIC": 0}},
    ):
        return ()
    hand = fixed_private_hand_entry_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
    )
    return (*hand, "activation.mana_cost.static_generic", "activation.tap_untap_cost.haste") if hand else ()


def distinct_land_entry_runtime_dependencies(program):
    from ..hand_entry_queries import DISTINCT_LAND_ENTRY_CAPABILITY, uses_distinct_land_entry
    from .effect_shape_walkers import nested_effects

    if (DISTINCT_LAND_ENTRY_CAPABILITY not in getattr(program, "capability_dependencies", ())
            and not any(uses_distinct_land_entry(effect.get("query")) for effect in nested_effects(program.effects))):
        return ()
    from ..compiler.activated_costs import activated_ability_cost
    from ..replacement.immutable import thaw_value
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    required = distinct_land_entry_capabilities(
        program.effects, program.target_schema, program.active_zone, program.cost_schema, program.coverage,
    )
    if (not required or program.event != "activate" or program.event_condition is not None
            or program.trigger_limit is not None or len(program.handlers) != 1):
        raise ValueError("Distinct-land entry counters require the complete untargeted battlefield activation")
    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (ability.builtin_semantic_key != program.key or ability.zones != ("battlefield",) or ability.mana_ability
            or ability.sorcery_speed or ability.activation_conditions or ability.activation_limit is not None
            or ability.target_schema is not None or activated_ability_cost(ability) != thaw_value(program.cost_schema)):
        raise ValueError("Distinct-land entry counters require the original mana and tap cost")
    return required


def landfall_hand_entry_dependencies(program):
    from ..replacement.immutable import FrozenMap
    from .effect_shape_walkers import nested_effects
    from .landfall_plains_return import LAND_CONDITION
    from .reanimation_followup import LANDFALL_ENTRY_CAPABILITY, landfall_entry_dependencies

    if (LANDFALL_ENTRY_CAPABILITY not in getattr(program, "capability_dependencies", ())
            and not any(row.get("op") == "put_card_from_hand" and row.get("schema_version") == LANDFALL_HAND_ENTRY_VERSION
                        for row in nested_effects(program.effects))):
        return ()
    if (len(program.effects) != 1 or (program.event, program.active_zone) != ("land.enter", "battlefield")
            or program.handlers or program.trigger_limit is not None or program.target_schema is not None
            or program.cost_schema is not None or FrozenMap(program.event_condition or {}) != LAND_CONDITION):
        raise ValueError("The linked hand entry requires the original controller's land entry")
    effect = program.effects[0]
    if (set(effect) != {"op", "player", "query", "tapped", "schema_version", "followup"}
            or effect["op"] != "put_card_from_hand" or effect["player"] != "$controller"
            or not isinstance(decode_hand_entry_followup(effect), LandfallHandEntry)):
        raise ValueError("Landfall requires the entire private entry and linked result")
    return landfall_entry_dependencies()


def hand_entry_followup_runtime_dependencies(program):
    """Recover the minimum runtime authority from nested effect payloads."""
    from .public_zone_move_capability_shapes import fixed_private_hand_entry_node_capabilities

    if (HAND_ENTRY_DRAW_REPEAT_CAPABILITY in getattr(program, "capability_dependencies", ())
            and not _hand_land_entry_draw_repeat_program_matches(program)):
        raise ValueError("The repeat requires its exact original self-entry effect")

    required = set(departure_draw_land_bounded_hand_runtime_dependencies(program))
    required.update(landfall_hand_entry_dependencies(program))
    required.update(distinct_land_entry_runtime_dependencies(program))

    def visit(value):
        if isinstance(value, Mapping):
            if value.get("op") == "put_card_from_hand" and VERSIONED_HAND_ENTRY_FIELDS.intersection(value):
                owned = fixed_private_hand_entry_node_capabilities(effects=(value,), target_schema=None,
                    mechanic_ids=("fixed-private-hand-entry", "fixed-public-zone-move"))
                followup = decode_hand_entry_followup(value)
                if isinstance(followup, LandfallHandEntry):
                    from .reanimation_followup import LANDFALL_ENTRY_CAPABILITY

                    valid = LANDFALL_ENTRY_CAPABILITY in owned and LANDFALL_ENTRY_CAPABILITY in required
                elif isinstance(followup, HandEntryDrawRepeat):
                    valid = (
                        set(HAND_ENTRY_DRAW_REPEAT_DEPENDENCIES) <= set(owned)
                        and _hand_land_entry_draw_repeat_program_matches(program)
                    )
                elif isinstance(followup, HandEntrySubtypeLife):
                    valid = set(HAND_ENTRY_SUBTYPE_LIFE_CAPABILITIES) <= set(owned)
                else:
                    valid = bool({HAND_ENTRY_FOLLOWUP_CAPABILITY, ATTACKING_CARD_ENTRY_CAPABILITY}.intersection(owned))
                if not valid:
                    raise ValueError("Private hand entry lacks its closed follow-up authority")
                required.update(owned)
            for child in value.values():
                visit(child)
        elif isinstance(value, (tuple, list)):
            for child in value:
                visit(child)

    visit((program.effects, program.target_schema))
    return tuple(sorted(required))
