from __future__ import annotations

"""Reuse the closed public query grammar only at an applied instruction."""

from . import regex_working_set as re
from ..native_rules import native
native_live_battlefield_quantity_alias = native.native_live_battlefield_quantity_alias
native_live_battlefield_quantity_text = native.native_live_battlefield_quantity_text
native_live_numeric_creature_quantity = native.native_live_numeric_creature_quantity
native_live_opponent_creature_color = native.native_live_opponent_creature_color
from ..characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec
from ..live_battlefield_quantity_model import (
    HALF_CONTROLLED_SUBTYPE_COUNT_VERSION, LiveBattlefieldQuantitySpec, owned_opponent_battlefield_quantity,
)
from ..object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
from ..target_numeric import TargetNumericCharacteristic, TargetNumericCharacteristicSpec, TargetNumericComparison


_TAPPED_OPPONENT_LANDS = ObjectQuerySpec(zones=("battlefield",), types_all=("land",), tapped=True)
_TAPPED_OPPONENT_LAND_COUNT = CharacteristicQuantitySpec(
    CharacteristicQuantityScope.OPPONENT_ZONES, query=_TAPPED_OPPONENT_LANDS,
)


def _fixed_numeric_creature_query(text: str) -> tuple[str, ObjectQuerySpec, bool] | None:
    parsed = native_live_numeric_creature_quantity(text, re)
    if parsed is None:
        return None
    statistic, at_least, value, other = parsed
    comparison = TargetNumericComparison.AT_LEAST if at_least else TargetNumericComparison.AT_MOST
    numeric = TargetNumericCharacteristicSpec(TargetNumericCharacteristic(statistic), comparison, value)
    return ('source_controller', ObjectQuerySpec(zones=('battlefield',), types_all=('creature',),
                                                numeric_characteristic=numeric), other)


def resolution_quantity(value: str, *, source_name: str, complete_value: bool = False):
    from .query_characteristic_templates import query_characteristic_quantity, query_characteristic_value

    if complete_value and value.lstrip()[:5].casefold() == "half ":
        from ..native_rules import native
        native_half_controlled_subtype_count_subject = native.native_half_controlled_subtype_count_subject

        from .public_state_queries import fixed_battlefield_query_subject

        subject = native_half_controlled_subtype_count_subject(value, re)
        parsed = fixed_battlefield_query_subject(subject) if subject is not None else None
        if parsed is None:
            return None
        try:
            return LiveBattlefieldQuantitySpec(*parsed, schema_version=HALF_CONTROLLED_SUBTYPE_COUNT_VERSION)
        except ValueError:
            return None
    text = native_live_battlefield_quantity_text(value, complete_value, re)
    mode = native_live_battlefield_quantity_alias(text, re) if text is not None else None
    if mode == "fewer-creatures":
        from ..live_battlefield_quantity_model import CREATURE_MEMBERS, FEWER_CREATURES_VERSION

        return LiveBattlefieldQuantitySpec("source_opponents", CREATURE_MEMBERS,
                                           schema_version=FEWER_CREATURES_VERSION)
    if mode == "controlled-nontoken-entrants":
        from ..live_battlefield_quantity_model import CONTROLLED_NONTOKEN_ENTRANTS_QUERY, CONTROLLED_NONTOKEN_ENTRANTS_VERSION

        return LiveBattlefieldQuantitySpec("source_controller", CONTROLLED_NONTOKEN_ENTRANTS_QUERY,
                                           schema_version=CONTROLLED_NONTOKEN_ENTRANTS_VERSION)
    if mode == "tapped-artifact-or-creature":
        return LiveBattlefieldQuantitySpec('source_controller', ObjectQuerySpec(
            zones=('battlefield',), types_any=('artifact', 'creature'), tapped=True,
        ))
    if mode == "tapped-opponent-creature":
        return LiveBattlefieldQuantitySpec("source_opponents", ObjectQuerySpec(
            zones=("battlefield",), types_all=("creature",), tapped=True,
        ))
    quantity = (query_characteristic_value(value, source_name=source_name) if complete_value
        else query_characteristic_quantity(value, source_name=source_name, definition_extensions=True))
    if quantity == _TAPPED_OPPONENT_LAND_COUNT:
        return LiveBattlefieldQuantitySpec("source_opponents", _TAPPED_OPPONENT_LANDS)
    if quantity is not None:
        from ..query_effect_amount_model import PublicQueryAmountSpec
        try:
            PublicQueryAmountSpec(quantity)
            return quantity
        except ValueError:
            pass
    if text is None:
        return None
    if mode == "owned-opponent":
        return owned_opponent_battlefield_quantity()
    if mode == "unlocked-doors":
        from ..shared_type_doors import RoomDoorQuantity

        return RoomDoorQuantity()
    if mode == "attacking-controller":
        return LiveBattlefieldQuantitySpec('any', ObjectQuerySpec(zones=('battlefield',),
            types_all=('creature',), state_predicate=PermanentStatePredicateSpec(attacking=True)), schema_version=3)
    if mode == "other-modified":
        text = 'other modified creatures you control'
    if mode == "bare":
        return None
    from .public_state_queries import fixed_battlefield_query_subject

    parsed = fixed_battlefield_query_subject(text) or _fixed_numeric_creature_query(text)
    if parsed is None and (color := native_live_opponent_creature_color(text, re)) is not None:
        controlled = fixed_battlefield_query_subject(f"{color} creatures you control")
        if controlled is not None:
            parsed = ('source_opponents', controlled[1], False)
    if parsed is None:
        return None
    try:
        return LiveBattlefieldQuantitySpec(parsed[0], parsed[1], parsed[2])
    except ValueError:
        try:
            return LiveBattlefieldQuantitySpec(parsed[0], parsed[1], parsed[2], schema_version=2)
        except ValueError:
            return None
