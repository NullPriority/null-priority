from __future__ import annotations

"""Graveyard Renew owner: {X}{B}{B}, Exile this card: decayed counter on X target creatures."""

from collections.abc import Mapping

from ..activation_x import (
    ANNOUNCED_ACTIVATION_X_CAPABILITY,
    ANNOUNCED_ACTIVATION_X_EXILE_CAPABILITY,
)
from ..replacement.immutable import FrozenMap
from ..target_cardinality import (
    ANNOUNCED_TARGET_SET_CAPABILITY,
    ANY_NUMBER_TARGET_CAPABILITY,
    AnnouncedTargetCardinality,
    selected_target_count_descriptor,
)


ANNOUNCED_X_DECAYED_CAPABILITY = "counter.producer.announced_x_decayed_targets"
ANNOUNCED_X_DECAYED_MECHANIC = "announced-x-decayed-counters"
ANNOUNCED_X_DECAYED_TEMPLATE = "announced-x-decayed-counter-targets-v1"

_DECAYED_BODY = "put a decayed counter on each of x target creatures."
_DECAYED_BODY_WITH_TIMING = "put a decayed counter on each of x target creatures. activate only as a sorcery."


def announced_x_decayed_target_schema() -> dict[str, object]:
    return {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "types_any": ["creature"],
        "count_parameter": AnnouncedTargetCardinality(
            selection="exact", parameter="x", schema_version=1
        ).to_dict(),
    }


def announced_x_decayed_effect() -> dict[str, object]:
    return {
        "op": "place_counters_on_targets",
        "schema_version": 2,
        "cards": "$targets",
        "maximum_targets": selected_target_count_descriptor(),
        "counter": "decayed",
        "amount": 1,
        "source": "$source",
        "announced_target_count": True,
    }


def announced_x_decayed_counters_template(ability, text: str):
    normalized = " ".join(text.strip().casefold().split())
    if (
        normalized not in (_DECAYED_BODY, _DECAYED_BODY_WITH_TIMING)
        or not ability.sorcery_speed
        or not ability.exile_source
        or ability.zones != ("graveyard",)
        or ability.announced_x_symbols != 1
        or ability.tap_source
        or ability.sacrifice_source
        or ability.discard_source
    ):
        return None
    from .counter_target_set_shapes import QUANTIFIED_COUNTER_MECHANIC

    return (
        ANNOUNCED_X_DECAYED_TEMPLATE,
        (announced_x_decayed_effect(),),
        announced_x_decayed_target_schema(),
        (
            ANNOUNCED_X_DECAYED_MECHANIC,
            QUANTIFIED_COUNTER_MECHANIC,
            "cr-115-targets",
            "cr-122-counters",
        ),
    )


def announced_x_decayed_dependencies(
    effects: object,
    target_schema: object,
    mechanic_ids: set[str],
) -> tuple[str, ...]:
    if (
        ANNOUNCED_X_DECAYED_MECHANIC not in mechanic_ids
        or not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not isinstance(target_schema, Mapping)
    ):
        return ()
    if FrozenMap(effects[0]) != FrozenMap(announced_x_decayed_effect()):
        return ()
    if FrozenMap(target_schema) != FrozenMap(announced_x_decayed_target_schema()):
        return ()
    from .counter_target_set_shapes import QUANTIFIED_COUNTER_CAPABILITY

    return (
        ANNOUNCED_X_DECAYED_CAPABILITY,
        ANNOUNCED_ACTIVATION_X_CAPABILITY,
        ANNOUNCED_ACTIVATION_X_EXILE_CAPABILITY,
        ANNOUNCED_TARGET_SET_CAPABILITY,
        ANY_NUMBER_TARGET_CAPABILITY,
        QUANTIFIED_COUNTER_CAPABILITY,
        "activation.source_zone_change.fixed",
        "counter.producer.fixed_permanent_target_set_effect",
        "counter.placement.quantity_replacement",
        "target.revalidate_resolution",
        "combat.trigger.decayed",
    )


__all__ = [
    "ANNOUNCED_X_DECAYED_CAPABILITY",
    "ANNOUNCED_X_DECAYED_MECHANIC",
    "ANNOUNCED_X_DECAYED_TEMPLATE",
    "announced_x_decayed_counters_template",
    "announced_x_decayed_dependencies",
    "announced_x_decayed_effect",
    "announced_x_decayed_target_schema",
]
