from __future__ import annotations

"""Closed queries for resolution-locked characteristic effects."""

from typing import Any, Mapping
from dataclasses import fields,replace

from ..creature_subtypes import canonical_creature_subtype
from ..object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
from .descriptor_template_common import player_target_schema
from .qualified_destruction_queries import creature_counter_absence_query


COUNTERLESS_CREATURES_QUERY = creature_counter_absence_query(None)
NONSNOW_CREATURES_QUERY = ObjectQuerySpec(
    zones=("battlefield",), types_all=("creature",), excluded_supertypes=("snow",),
)
CONTROLLED_FLYING_CREATURES_QUERY = ObjectQuerySpec(
    zones=("battlefield",), controller="$controller", types_all=("creature",), keywords_all=("flying",),
)
SOURCE_ATTACK_SET = "source-attack-resolution-set"
CONTROLLED_MODIFIED_ATTACKERS = ObjectQuerySpec(
    zones=("battlefield",), controller="$controller", types_all=("creature",),
    state_predicate=PermanentStatePredicateSpec(attacking=True, modified=True),
)
OTHER_MODIFIED_ATTACKERS = ObjectQuerySpec(
    zones=("battlefield",), types_all=("creature",), exclude_ref="$source.zone_object",
    state_predicate=PermanentStatePredicateSpec(attacking=True, modified=True),
)
ATTACKING_FLYERS = ObjectQuerySpec(
    zones=("battlefield",), types_all=("creature",), keywords_all=("flying",),
    state_predicate=PermanentStatePredicateSpec(attacking=True),
)
OTHER_ATTACKING_CONTROLLED_FLYING_CREATURES_QUERY = ObjectQuerySpec(
    zones=("battlefield",),
    controller="$controller",
    types_all=("creature",),
    keywords_all=("flying",),
    exclude_ref="$source.zone_object",
    state_predicate=PermanentStatePredicateSpec(attacking=True),
)
CONTROLLED_TREEFOLK_AND_FORESTS_QUERY = ObjectQuerySpec(
    zones=("battlefield",), controller="$controller",
    any_of=(
        ObjectQuerySpec(zones=("battlefield",), subtypes_all=("treefolk",)),
        ObjectQuerySpec(zones=("battlefield",), types_all=("land",), subtypes_all=("forest",)),
    ),
)

_PLAYER_TARGET_SCHEMAS = (player_target_schema(), player_target_schema("opponent"))


def _public_state_is_closed(
    state: PermanentStatePredicateSpec | None,
) -> bool:
    if state is None:
        return True
    supported = (
        PermanentStatePredicateSpec(minimum_total_counter_count=1),
        PermanentStatePredicateSpec(attacking=True),
        PermanentStatePredicateSpec(blocking=True),
        PermanentStatePredicateSpec(enchanted=True),
        PermanentStatePredicateSpec(equipped=True),
        PermanentStatePredicateSpec(modified=True),
        PermanentStatePredicateSpec(
            counter_name="+1/+1",
            minimum_counter_count=1,
        ),
    )
    return state.to_dict() in tuple(value.to_dict() for value in supported)


def _target_schema_is_closed(
    target_schema: Mapping[str, Any] | None,
) -> bool:
    return (isinstance(target_schema, Mapping)
            and type(target_schema.get("count")) is int
            and dict(target_schema) in _PLAYER_TARGET_SCHEMAS)


def fixed_resolution_characteristic_query_is_closed(
    query: ObjectQuerySpec,
    *,
    target_schema: Mapping[str, Any] | None,
) -> bool:
    """Validate one shared controlled or public resolution-time set."""

    if query.state_predicate is not None and query.state_predicate.counter_absence is not None:
        return target_schema is None and query == COUNTERLESS_CREATURES_QUERY
    if "snow" in query.excluded_supertypes:
        return target_schema is None and query == NONSNOW_CREATURES_QUERY
    if query in (CONTROLLED_TREEFOLK_AND_FORESTS_QUERY, OTHER_ATTACKING_CONTROLLED_FLYING_CREATURES_QUERY):
        return target_schema is None
    if query.any_of:
        # Preserve the existing homogeneous creature-subtype disjunction when
        # the shared parser serializes it as flat receiver alternatives.
        empty=ObjectQuerySpec(zones=('battlefield',))
        subtypes=[]
        for part in query.any_of:
            if len(part.subtypes_all)!=1 or any(
                getattr(part,item.name)!=getattr(empty,item.name)
                for item in fields(part)
                if not item.name.startswith('_') and item.name not in {'zones','subtypes_all'}
            ):return False
            subtypes.extend(part.subtypes_all)
        equivalent=replace(query,any_of=(),subtypes_any=tuple(sorted(set(subtypes))))
        return fixed_resolution_characteristic_query_is_closed(equivalent,target_schema=target_schema)

    if (
        query.zones != ("battlefield",)
        or query.any_of
        or query.commander is not None
        or query.owner is not None
        or query.types_any
        or query.colors_any
        or query.keywords_all
        or query.keywords_none
        or query.tapped is not None
        or query.include_phased_out
        or query.known_to_actor is not None
        or not _public_state_is_closed(query.state_predicate)
        or query.exclude_ref not in {None, "$source", "$source.zone_object"}
    ):
        return False
    if query.controller == "$controller":
        if target_schema is not None or query.excluded_controllers:
            return False
    elif query.controller == "$target.0":
        if query.excluded_controllers or not _target_schema_is_closed(
            target_schema
        ):
            return False
    elif query.controller is None:
        if target_schema is not None or query.excluded_controllers not in {
            (),
            ("$controller",),
        }:
            return False
    else:
        return False

    if any(
        canonical_creature_subtype(value) != value
        for value in (
            *query.subtypes_all,
            *query.subtypes_any,
            *query.excluded_subtypes,
        )
    ):
        return False
    if (
        not set(query.types_all)
        <= {"artifact", "creature", "enchantment", "land", "planeswalker"}
        or not set(query.excluded_types)
        <= {"artifact", "creature", "enchantment", "land", "planeswalker"}
        or not set(query.supertypes_all) <= {"legendary", "snow"}
        or any(value not in "WUBRG" for value in query.colors_all)
        or any(value not in "WUBRG" for value in query.colors_any)
        or query.minimum_color_count not in {None, 2}
        or query.colorless not in {None, True}
    ):
        return False
    qualifier_groups = sum(
        bool(value)
        for value in (
            query.excluded_types,
            query.subtypes_all,
            query.subtypes_any,
            query.excluded_subtypes,
            query.supertypes_all,
            query.colors_all,
            query.colors_any,
            query.colors_none,
            query.minimum_color_count is not None,
            query.colorless is not None,
            query.token is not None,
            query.state_predicate is not None,
            query.numeric_characteristic is not None,
        )
    )
    if qualifier_groups > 2:
        return False
    if query.exclude_ref is not None and not (
        query.controller == "$controller"
        or query.state_predicate is not None
        or query == ObjectQuerySpec(
            zones=("battlefield",), types_all=("creature",),
            exclude_ref="$source.zone_object",
        )
    ):
        return False
    return bool(
        query.types_all
        or qualifier_groups
        or query.controller is not None
    )


__all__ = ["fixed_resolution_characteristic_query_is_closed"]
