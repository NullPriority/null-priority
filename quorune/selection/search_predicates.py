"""Evaluate one closed hidden-search predicate against a supplied card row."""

from __future__ import annotations

from typing import Any, Mapping

from ..errors import GameRuleError
from ..library_search_model import (
    DISTINCT_DRAGON_EXCLUDED_NAME_FIELD, SEARCH_SUBTYPES,
    counted_search_colorless_qualifier, mana_cost_search_predicate_matches,
)
from ..object_predicate import ObjectQueryError, ObjectQuerySpec
from ..object_query import object_matches_query


def search_leaf_matches(row, record, query: ObjectQuerySpec, selector: Mapping[str, Any]) -> bool:
    if not object_matches_query(row, query):
        return False
    names = {
        str(value).casefold() for value in selector.get("names") or []
    }
    if names and record.name.casefold() not in names:
        return False
    excluded_name = selector.get(DISTINCT_DRAGON_EXCLUDED_NAME_FIELD)
    if excluded_name is not None:
        from ..carddb_characteristics import library_card_rules_names

        rules_names = {name.casefold().replace("Ã¢â‚¬â„¢", "'") for name in library_card_rules_names(record)}
        if excluded_name.casefold().replace("Ã¢â‚¬â„¢", "'") in rules_names:
            return False
    mana_value = selector.get("mana_value")
    if mana_value is not None:
        constraint = (
            dict(mana_value)
            if isinstance(mana_value, Mapping)
            else {"equal": mana_value}
        )
        if 'equal' in constraint and constraint['equal'] is None:
            # CR701.23c: an undefined quality permits searching, but no
            # card can be found. It must not become an unrestricted query.
            return False
        if (
            constraint.get("equal") is not None
            and row.mana_value != float(constraint["equal"])
        ):
            return False
        if (
            constraint.get("minimum") is not None
            and row.mana_value < float(constraint["minimum"])
        ):
            return False
        if (
            constraint.get("maximum") is not None
            and row.mana_value > float(constraint["maximum"])
        ):
            return False
    predicate = selector.get("predicate")
    if predicate in {None, ""}:
        return True
    if predicate == "noncreature":
        return "creature" not in row.types
    if predicate == "instant_or_sorcery":
        return bool(set(row.types).intersection({"instant", "sorcery"}))
    mana_cost_match = mana_cost_search_predicate_matches(
        predicate,
        record,
        zone=row.zone,
    )
    if mana_cost_match is not None:
        return mana_cost_match
    if predicate == "land_with_basic_land_type":
        return (
            "land" in row.types
            and bool(
                set(row.subtypes).intersection(
                    {"plains", "island", "swamp", "mountain", "forest"}
                )
            )
        )
    raise GameRuleError(f"Unsupported search predicate {predicate!r}")


def validate_search_excluded_types(selector, zones):
    from ..errors import GameRuleError
    from ..library_search_model import is_noncreature_artifact_search_selector

    if "excluded_types" in selector and (
            tuple(zones) != ("library",) or not is_noncreature_artifact_search_selector(selector)):
        raise GameRuleError("Semantic search selector type exclusions are unsupported")


def search_characteristic_query(
    selector: Mapping[str, Any], zone: str, *, entry_x_search: bool,
) -> ObjectQuerySpec:
    validate_search_excluded_types(selector, (zone,))
    excluded_subtypes = selector.get("excluded_subtypes", ())
    if excluded_subtypes and (
        not entry_x_search or not isinstance(excluded_subtypes, (list, tuple)) or tuple(excluded_subtypes) != ("human",)
    ):
        raise GameRuleError("The negative subtype selector requires the exact self-entry search")
    subtypes_any = selector.get("subtypes_any", ())
    if (
        not isinstance(subtypes_any, (list, tuple))
        or any(type(value) is not str or value not in SEARCH_SUBTYPES for value in subtypes_any)
    ):
        raise GameRuleError("Semantic search selector subtype is outside the closed vocabulary")
    try:
        return ObjectQuerySpec(
            zones=(zone,),
            types_all=tuple(selector.get("types") or ()),
            types_any=tuple(selector.get("types_any") or ()),
            excluded_types=tuple(selector.get("excluded_types") or ()),
            subtypes_all=tuple(selector.get("subtypes") or ()),
            subtypes_any=tuple(selector.get("subtypes_any") or ()),
            excluded_subtypes=tuple(excluded_subtypes),
            supertypes_all=tuple(selector.get("supertypes") or ()),
            colors_all=tuple(selector.get("colors") or ()),
            colors_any=tuple(selector.get("colors_any") or ()),
            colorless=counted_search_colorless_qualifier(selector),
        )
    except (ObjectQueryError, TypeError, ValueError) as exc:
        raise GameRuleError("Malformed semantic search selector") from exc
