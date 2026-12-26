from __future__ import annotations

"""Closed canonical ObjectQuery alternatives for private hand entry."""

from typing import Any, Mapping
from .object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
from .object_query import count_objects, object_matches_query
from .creature_subtypes import canonical_creature_subtype
from .mana_value_filter import ManaValueComparison, ManaValueFilter

PERMANENT_TYPES = ('artifact', 'battle', 'creature', 'enchantment', 'land', 'planeswalker')
HISTORIC_QUERY_KIND = 'hand_entry_query_union'
CREATURE_OR_LAND_QUERY_KIND = "hand_entry_creature_or_land"
CREATURE_OR_SPACECRAFT_KIND = "hand_entry_creature_or_spacecraft_distinct_land_counters"
DISTINCT_LAND_ENTRY_CAPABILITY = "activation.hand_to_battlefield.creature_or_spacecraft_distinct_land_counters"
DISTINCT_LAND_COUNTER_CAPABILITY = "counter.producer.distinct_land_hand_entry"
DAMAGE_PERMANENT_HAND_KIND = "combat_damage_bounded_hand_permanent"
LAND_COUNT_PERMANENT_HAND_KIND = "controlled_land_count_bounded_hand_permanent"
LAND_COUNT_PERMANENT_HAND_CAPABILITY = "zone.move.departure_draw_land_bounded_permanent"
ATTACKING_CREATURE_COUNT_HAND_KIND = "controlled_attacking_creature_count_bounded_hand_creature"
CAST_X_PERMANENT_HAND_KIND = "cast_x_bounded_hand_permanent"


def cast_x_permanent_hand_query():
    return {"kind": CAST_X_PERMANENT_HAND_KIND, "schema_version": 1, "limit": "$context.announced_x"}


def _cast_x_bounded_hand_query(value, *, resolved):
    limit = value.get("limit")
    valid_limit = type(limit) is int and limit >= 0
    if not resolved and limit == "$context.announced_x":
        valid_limit = True
    if (set(value) != {"kind", "schema_version", "limit"} or type(value["schema_version"]) is not int
            or value["schema_version"] != 1 or not valid_limit):
        raise ValueError("Announced-X hand entry requires its closed announced X bound")
    return ObjectQuerySpec(zones=("hand",), types_any=PERMANENT_TYPES)


def bind_cast_x_permanent_hand_query(item, raw_effect):
    query = raw_effect.get("query") if isinstance(raw_effect, Mapping) else None
    if not isinstance(query, Mapping) or query.get("kind") != CAST_X_PERMANENT_HAND_KIND:
        return raw_effect
    if raw_effect.get("op") != "put_card_from_hand" or dict(query) != cast_x_permanent_hand_query():
        raise ValueError("Announced-X hand entry requires its exact unbound query")
    announced = getattr(item, "x_value", None)
    if type(announced) is not int or announced < 0:
        raise ValueError("Announced-X hand entry requires a nonnegative integer X")
    return {**raw_effect, "query": {**query, "limit": announced}}


def land_count_permanent_hand_query():
    return {"kind": LAND_COUNT_PERMANENT_HAND_KIND, "schema_version": 1}


def _land_count_permanent_hand_query(value, *, resolved):
    fields = {"kind", "schema_version"}
    if (type(value.get("schema_version")) is not int or value["schema_version"] != 1
            or set(value) not in (fields, fields | {"limit"})
            or (resolved or "limit" in value)
            and (type(value.get("limit")) is not int or value["limit"] < 0)):
        raise ValueError("Land-bounded hand entry requires its closed current-land-count query")
    return ObjectQuerySpec(zones=("hand",), types_any=PERMANENT_TYPES)


def bind_land_count_permanent_hand_query(descriptor, query, actor):
    if not isinstance(descriptor, Mapping) or descriptor.get("kind") != LAND_COUNT_PERMANENT_HAND_KIND:
        return descriptor
    if descriptor != land_count_permanent_hand_query():
        raise ValueError("The hand query must measure the current lands of the choosing player")
    from .player_maximum_model import LAND_COUNT_METRIC

    lands = LAND_COUNT_METRIC.predicate()
    count = count_objects(query.objects(zones=("battlefield",), controller=actor), lands)
    return {**descriptor, "limit": count}


def attacking_creature_count_hand_query():
    return {"kind": ATTACKING_CREATURE_COUNT_HAND_KIND, "schema_version": 1}


def _attacking_creature_count_hand_query(value, *, resolved):
    fields = {"kind", "schema_version"}
    if (type(value.get("schema_version")) is not int or value["schema_version"] != 1
            or set(value) not in (fields, fields | {"limit"})
            or (resolved or "limit" in value)
            and (type(value.get("limit")) is not int or value["limit"] < 0)):
        raise ValueError("Attacking-creature-count hand entry requires its closed current-attacker query")
    return ObjectQuerySpec(zones=("hand",), types_all=("creature",), token=False)


def bind_attacking_creature_count_hand_query(descriptor, query, actor):
    if not isinstance(descriptor, Mapping) or descriptor.get("kind") != ATTACKING_CREATURE_COUNT_HAND_KIND:
        return descriptor
    if dict(descriptor) != attacking_creature_count_hand_query():
        raise ValueError("The hand query must measure the current attacking creatures of the choosing player")
    attackers = ObjectQuerySpec(
        zones=("battlefield",), types_all=("creature",), state_predicate=PermanentStatePredicateSpec(attacking=True),
    )
    count = count_objects(query.objects(zones=("battlefield",), controller=actor), attackers)
    return {**descriptor, "limit": count}


def damage_permanent_hand_query():
    return {"kind": DAMAGE_PERMANENT_HAND_KIND, "schema_version": 1, "amount": "$context.amount"}


def _damage_bounded_hand_query(value, *, resolved):
    amount = value.get("amount")
    valid_amount = type(amount) is int and amount > 0
    if not resolved and amount == "$context.amount":
        valid_amount = True
    if (set(value) != {"kind", "schema_version", "amount"} or type(value["schema_version"]) is not int
            or value["schema_version"] != 1 or not valid_amount):
        raise ValueError("Combat-damage hand entry requires its represented damage amount")
    return ObjectQuerySpec(zones=("hand",), types_any=PERMANENT_TYPES)


def historic_hand_entry_queries() -> tuple[ObjectQuerySpec, ...]:
    return (
        ObjectQuerySpec(zones=('hand',), types_all=('artifact',)),
        ObjectQuerySpec(zones=('hand',), types_any=PERMANENT_TYPES, supertypes_all=('legendary',)),
        ObjectQuerySpec(zones=('hand',), types_all=('enchantment',), subtypes_all=('saga',)),
    )


def historic_hand_entry_query_descriptor() -> dict[str, Any]:
    return {
        'kind': HISTORIC_QUERY_KIND,
        'schema_version': 1,
        'alternatives': [query.canonical_dict() for query in historic_hand_entry_queries()],
    }


def creature_or_land_hand_entry_queries() -> tuple[ObjectQuerySpec, ...]:
    return (
        ObjectQuerySpec(zones=("hand",), types_all=("creature",)),
        ObjectQuerySpec(zones=("hand",), types_all=("land",)),
    )


def creature_or_land_hand_entry_query_descriptor() -> dict[str, Any]:
    return {
        "kind": CREATURE_OR_LAND_QUERY_KIND, "schema_version": 1,
        "alternatives": [query.canonical_dict() for query in creature_or_land_hand_entry_queries()],
    }


def creature_or_spacecraft_entry_queries() -> tuple[ObjectQuerySpec, ...]:
    return (
        ObjectQuerySpec(zones=("hand",), types_all=("creature",)),
        ObjectQuerySpec(zones=("hand",), subtypes_all=("spacecraft",)),
    )


def creature_or_spacecraft_entry_query():
    return {
        "kind": CREATURE_OR_SPACECRAFT_KIND, "schema_version": 1,
        "alternatives": [query.canonical_dict() for query in creature_or_spacecraft_entry_queries()],
    }


def uses_distinct_land_entry(query):
    return isinstance(query, Mapping) and query.get("kind") == CREATURE_OR_SPACECRAFT_KIND


def _single_hand_query_is_closed(query: ObjectQuerySpec) -> bool:
    if query.mana_value_max is not None:
        return (
            query == ObjectQuerySpec(
                zones=('hand',), types_all=('creature',),
                mana_value_max=query.mana_value_max, token=False,
            )
            and 0 <= query.mana_value_max <= 20
        )
    standard = ObjectQuerySpec(
        zones=('hand',), types_all=query.types_all, types_any=query.types_any,
        subtypes_all=query.subtypes_all, supertypes_all=query.supertypes_all,
        colors_any=query.colors_any, minimum_color_count=query.minimum_color_count,
    )
    if standard != query:
        return False
    if query.types_all==('land',):
        return not query.types_any and not query.subtypes_all and not query.colors_any and query.minimum_color_count is None and query.supertypes_all in {(),('basic',)}
    if query.types_all==('creature',):
        if query.subtypes_all:
            return (len(query.subtypes_all) == 1 and canonical_creature_subtype(query.subtypes_all[0]) is not None
                and not query.types_any and not query.supertypes_all and not query.colors_any
                and query.minimum_color_count is None)
        return not query.types_any and not query.supertypes_all and len(query.colors_any)<=2 and query.minimum_color_count in {None,2} and not(query.colors_any and query.minimum_color_count is not None)
    if query.types_all==('artifact',):
        return not query.types_any and query.subtypes_all in {(),('equipment',)} and not query.supertypes_all and not query.colors_any and query.minimum_color_count is None
    return (query.types_any == PERMANENT_TYPES and not query.types_all and query.subtypes_all in {(), ("minotaur",)}
            and not query.supertypes_all and not query.colors_any and query.minimum_color_count is None)


def decode_hand_entry_queries(value: Mapping[str, Any], *, resolved=False) -> tuple[ObjectQuerySpec, ...]:
    if not isinstance(value, Mapping):
        raise ValueError('Hand entry query must be an object')
    from .rules.dragon_attack_hand_entry import HAND_QUERY_KIND as DRAGON_ATTACK_QUERY, decode_hand_query
    if value.get('kind') == DRAGON_ATTACK_QUERY:
        return (decode_hand_query(value),)
    if value.get("kind") == LAND_COUNT_PERMANENT_HAND_KIND:
        return (_land_count_permanent_hand_query(value, resolved=resolved),)
    if value.get("kind") == ATTACKING_CREATURE_COUNT_HAND_KIND:
        return (_attacking_creature_count_hand_query(value, resolved=resolved),)
    if value.get("kind") == CAST_X_PERMANENT_HAND_KIND:
        return (_cast_x_bounded_hand_query(value, resolved=resolved),)
    if value.get("kind") == DAMAGE_PERMANENT_HAND_KIND:
        return (_damage_bounded_hand_query(value, resolved=resolved),)
    from .rules.permanent_subtype_hand_queries import PERMANENT_SUBTYPE_HAND_KIND, decode_permanent_subtype_hand_query
    if value.get('kind')==PERMANENT_SUBTYPE_HAND_KIND:
        return (decode_permanent_subtype_hand_query(value),)
    if value.get("kind") == CREATURE_OR_LAND_QUERY_KIND or uses_distinct_land_entry(value):
        if (set(value) != {"kind", "schema_version", "alternatives"}
                or type(value["schema_version"]) is not int or value["schema_version"] != 1
                or not isinstance(value["alternatives"], (list, tuple))):
            raise ValueError("Hand entry requires a closed versioned union")
        queries = tuple(ObjectQuerySpec.from_dict(raw) for raw in value["alternatives"])
        expected = creature_or_spacecraft_entry_queries() if uses_distinct_land_entry(value) else creature_or_land_hand_entry_queries()
        if queries != expected:
            raise ValueError("Hand entry must keep both exact queries")
        return queries
    if value.get('kind') == HISTORIC_QUERY_KIND:
        if (
            set(value) != {'kind', 'schema_version', 'alternatives'}
            or type(value['schema_version']) is not int
            or value['schema_version'] != 1
            or not isinstance(value['alternatives'], (list, tuple))
        ):
            raise ValueError('Hand entry alternatives require the closed versioned schema')
        queries = tuple(ObjectQuerySpec.from_dict(raw) for raw in value['alternatives'])
        if queries != historic_hand_entry_queries():
            raise ValueError('Hand entry alternatives must be the canonical historic permanent union')
        return queries
    query = ObjectQuerySpec.from_dict(value)
    if not _single_hand_query_is_closed(query):
        raise ValueError('Private hand-entry query is outside the closed family')
    return (query,)


def hand_entry_matches(row, queries: tuple[ObjectQuerySpec, ...], *, descriptor=None) -> bool:
    kind = descriptor.get("kind") if descriptor is not None else None
    if kind in {
        LAND_COUNT_PERMANENT_HAND_KIND,
        ATTACKING_CREATURE_COUNT_HAND_KIND,
        CAST_X_PERMANENT_HAND_KIND,
        DAMAGE_PERMANENT_HAND_KIND,
    }:
        bound = descriptor["amount" if kind == DAMAGE_PERMANENT_HAND_KIND else "limit"]
        if not ManaValueFilter(ManaValueComparison.AT_MOST, bound).matches(row.mana_value):
            return False
    return any(object_matches_query(row, query) for query in queries)


def hand_entry_query_capabilities(value):
    if uses_distinct_land_entry(value):
        from .object_predicate import object_query_capabilities

        queries = decode_hand_entry_queries(value)
        # Choice transport alone cannot authorize prospective counter instructions.
        return (DISTINCT_LAND_ENTRY_CAPABILITY, DISTINCT_LAND_COUNTER_CAPABILITY,
                "quantity_expression.distinct_public_names", "counter.placement.quantity_replacement",
                *dict.fromkeys(cap for query in queries for cap in object_query_capabilities(query)))
    from .rules.dragon_attack_hand_entry import CAPABILITY as DRAGON_ATTACK_CAP
    from .rules.dragon_attack_hand_entry import HAND_QUERY_KIND as DRAGON_ATTACK_QUERY, decode_hand_query
    if isinstance(value, Mapping) and value.get('kind') == DRAGON_ATTACK_QUERY:
        decode_hand_query(value)
        return (DRAGON_ATTACK_CAP,)
    from .rules.permanent_subtype_hand_queries import (
        PERMANENT_SUBTYPE_HAND_KIND, PERMANENT_SUBTYPE_HAND_CAPABILITY, decode_permanent_subtype_hand_query,
    )
    if isinstance(value,Mapping) and value.get('kind')==PERMANENT_SUBTYPE_HAND_KIND:
        decode_permanent_subtype_hand_query(value)
        return (PERMANENT_SUBTYPE_HAND_CAPABILITY,)
    if isinstance(value, Mapping) and value.get("kind") == LAND_COUNT_PERMANENT_HAND_KIND:
        _land_count_permanent_hand_query(value, resolved=False)
        from .mana_value_filter import MANA_VALUE_FILTER_CAPABILITY
        from .object_predicate import object_query_capabilities
        from .player_maximum_model import LAND_COUNT_METRIC

        return (LAND_COUNT_PERMANENT_HAND_CAPABILITY, MANA_VALUE_FILTER_CAPABILITY,
                *object_query_capabilities(LAND_COUNT_METRIC.predicate()))
    if isinstance(value, Mapping) and value.get("kind") == ATTACKING_CREATURE_COUNT_HAND_KIND:
        _attacking_creature_count_hand_query(value, resolved=False)
        from .mana_value_filter import MANA_VALUE_FILTER_CAPABILITY
        from .object_predicate import object_query_capabilities

        attackers = ObjectQuerySpec(
            zones=("battlefield",), types_all=("creature",), state_predicate=PermanentStatePredicateSpec(attacking=True),
        )
        return (MANA_VALUE_FILTER_CAPABILITY, *object_query_capabilities(attackers))
    if isinstance(value, Mapping) and value.get("kind") == CAST_X_PERMANENT_HAND_KIND:
        _cast_x_bounded_hand_query(value, resolved=False)
        from .mana_value_filter import MANA_VALUE_FILTER_CAPABILITY
        from .query_effect_amount_model import DECLARED_AMOUNT_CAPABILITY
        return (DECLARED_AMOUNT_CAPABILITY, MANA_VALUE_FILTER_CAPABILITY)
    if isinstance(value, Mapping) and value.get("kind") == DAMAGE_PERMANENT_HAND_KIND:
        _damage_bounded_hand_query(value, resolved=False)
        from .rules.controlled_subtype_damage_batch import COMBAT_CAPABILITY
        return (COMBAT_CAPABILITY,)
    return ()
