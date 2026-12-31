from __future__ import annotations

"""Whole-value aggregate grammar over the shared public battlefield query."""

from . import regex_working_set as re

from ..object_predicate import ObjectQuerySpec
from ..public_characteristic_aggregate_model import (
    CONTROLLED_CREATURES_POWER_QUERY, PublicCharacteristicAggregateSpec,
)
from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number
from ..scalar_effect_amount_model import ScalarAmountOrigin,ScalarEffectAmountSpec


_DISTINCT_QUERIES = {
    ('power', 'creatures you control'): CONTROLLED_CREATURES_POWER_QUERY,
    ('mana value', 'nonland permanents you control'): ObjectQuerySpec(zones=('battlefield',), excluded_types=('land',)),
    ('mana value', 'cards in your graveyard'): ObjectQuerySpec(zones=('graveyard',), token=False),
    ('mana value', 'nonland cards in your graveyard'): ObjectQuerySpec(zones=('graveyard',), token=False, excluded_types=('land',)),
    ('mana value', 'instant and sorcery cards in your graveyard'): ObjectQuerySpec(zones=('graveyard',), token=False,
                                                                               types_any=('instant', 'sorcery')),
}


_DISTINCT_THRESHOLD = re.compile(
    rf"you control (?P<prefix>at least )?(?P<count>{FIXED_COUNT_PATTERN})(?P<suffix> or more)? "
    r"creatures with different powers",
    re.I,
)
_TOTAL_POWER_THRESHOLD = re.compile(
    rf"(?:creatures you control have total (?P<field>power|toughness)|the total (?P<field2>power|toughness) of creatures you control is) "
    rf"(?P<count>{FIXED_COUNT_PATTERN}) or greater",
    re.I,
)


def public_creature_power_threshold(text: str):
    from ..continuous_conditions import FixedPublicStateConditionKind, FixedPublicStateConditionSpec

    normalized = " ".join(text.strip().rstrip(".").split())
    distinct = _DISTINCT_THRESHOLD.fullmatch(normalized)
    total = _TOTAL_POWER_THRESHOLD.fullmatch(normalized)
    if distinct is None and total is None:
        return None
    if distinct is not None and bool(distinct["prefix"]) == bool(distinct["suffix"]):
        return None
    amount = fixed_number((distinct or total)["count"])
    if amount == 0:
        return None
    characteristic = "power" if distinct is not None else (total["field"] or total["field2"]).casefold()
    aggregate = PublicCharacteristicAggregateSpec(
        characteristic, "distinct_count" if distinct is not None else "sum",
        "source_controller", CONTROLLED_CREATURES_POWER_QUERY, schema_version=2 if distinct is not None else 1,
    )
    return FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.PUBLIC_POWER_AGGREGATE_AT_LEAST,
        amount=amount, schema_version=9, aggregate=aggregate,
    )


def other_creature_growth_amount(value: str) -> ScalarEffectAmountSpec | None:
    """A source-bound combat bonus uses the same maximum for both stats."""
    characteristic = {
        "the greatest power among other creatures you control": "power",
        "the greatest power and/or toughness among other creatures you control": "power_or_toughness",
    }.get(" ".join(value.casefold().split()))
    if characteristic is None:
        return None
    aggregate = PublicCharacteristicAggregateSpec(
        characteristic, "maximum", "source_controller", CONTROLLED_CREATURES_POWER_QUERY, schema_version=7,
    )
    return ScalarEffectAmountSpec(ScalarAmountOrigin.PUBLIC_AGGREGATE, schema_version=3, aggregate=aggregate)


def public_characteristic_aggregate(value:str):
    normalized = " ".join(value.strip().rstrip(".").split())
    if normalized.casefold().endswith("among other creatures you control"):
        from ..native_rules import native
        ScalarAmountRuntime = native.ScalarAmountRuntime

        if ScalarAmountRuntime.other_creature_toughness_maximum_text(normalized):
            aggregate = PublicCharacteristicAggregateSpec(
                "toughness", "maximum", "source_controller", CONTROLLED_CREATURES_POWER_QUERY, schema_version=5,
            )
            return ScalarEffectAmountSpec(ScalarAmountOrigin.PUBLIC_AGGREGATE, schema_version=3, aggregate=aggregate)
    distinct = re.fullmatch(r'(?:the number of )?different (?P<field>power|mana value) among (?P<objects>.+)',
                            value.strip().rstrip('.'), re.I)
    if distinct is not None:
        field = distinct['field'].casefold()
        query = _DISTINCT_QUERIES.get((field, distinct['objects'].casefold()))
        if query is None:
            return None
        aggregate = PublicCharacteristicAggregateSpec(field.replace(' ', '_'), 'distinct_count',
                                                     'source_controller', query, schema_version=2)
        return ScalarEffectAmountSpec(ScalarAmountOrigin.PUBLIC_AGGREGATE, schema_version=3, aggregate=aggregate)
    subtype_mv = re.fullmatch(
        r"(?:the )?(?:greatest|highest) mana value among (?P<objects>.+)",
        normalized, re.I,
    )
    if subtype_mv is not None:
        from .public_state_queries import fixed_characteristic_battlefield_query_subject

        parsed = fixed_characteristic_battlefield_query_subject(subtype_mv["objects"])
        if parsed is None or parsed[0] != "source_controller" or parsed[2]:
            return None
        try:
            aggregate = PublicCharacteristicAggregateSpec(
                "mana_value", "maximum", parsed[0], parsed[1], schema_version=6,
            )
            return ScalarEffectAmountSpec(ScalarAmountOrigin.PUBLIC_AGGREGATE, schema_version=3, aggregate=aggregate)
        except (ValueError, TypeError):
            return None
    match=re.fullmatch(r'(?:the )?(?P<reduction>total|greatest|highest) (?P<field>power|toughness) (?:among|of) (?P<objects>.+)',value.strip().rstrip('.'),re.I)
    if match is None:return None
    from .public_state_queries import fixed_characteristic_battlefield_query_subject
    parsed=fixed_characteristic_battlefield_query_subject(match['objects'])
    if parsed is None or parsed[2]:return None
    try:
        aggregate=PublicCharacteristicAggregateSpec(match['field'].casefold(),
            'sum' if match['reduction'].casefold()=='total' else 'maximum',parsed[0],parsed[1])
        return ScalarEffectAmountSpec(ScalarAmountOrigin.PUBLIC_AGGREGATE,schema_version=3,aggregate=aggregate)
    except (ValueError,TypeError):return None
