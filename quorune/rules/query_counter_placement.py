"""Query-scoped counter placement on matching battlefield permanents."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
import re
from typing import Any

from ..counter_names import normalized_counter_name
from ..object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec

QUERY_COUNTER_FIELD = "query_counter_placement"
QUERY_COUNTER_OP = "counter_all_subtype"
QUERY_COUNTER_TEMPLATE = "query-counter-placement-v1"
QUERY_COUNTER_CAPABILITIES = ("counter.producer.fixed_effect",)
_ALLOWED_RELATIONS = frozenset({"controller", "opponents", "any"})
_EFFECT_KEYS = frozenset({"op", "query", "counter", "amount", "source", "relation", QUERY_COUNTER_FIELD})
_TOUGHNESS_EFFECT_KEYS = frozenset({
    "op", "query", "counter", "source", "relation", "per_object_characteristic", "exclude_source", QUERY_COUNTER_FIELD,
})

_PATTERN = re.compile(
    r"^put\s+(?P<count>a|an|one|two|three|four|five|\d+)\s+"
    r"(?P<counter>\+1/\+1|-1/-1)\s+counters?\s+on\s+each\s+"
    r"(?P<subject>modified\s+creature)\s+"
    r"(?P<relation>you\s+control|your\s+opponents\s+control)\.?$",
    re.IGNORECASE,
)
_TOUGHNESS_PATTERN = re.compile(
    r"^put\s+a\s+number\s+of\s+(?P<counter>\+1/\+1|-1/-1)\s+counters?\s+on\s+each\s+"
    r"(?P<other>other\s+)?creature\s+"
    r"(?P<relation>you\s+control)\s+equal\s+to\s+(?:that\s+creature['’]s|its)\s+toughness\.?$",
    re.IGNORECASE,
)
_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5}


def query_counter_placement_effect(
    query: ObjectQuerySpec,
    *,
    counter: str,
    amount: int,
    relation: str,
) -> dict[str, Any]:
    if query.zones != ("battlefield",) or query.controller is not None or query.excluded_controllers:
        raise ValueError("Query counter placement must be an unbound battlefield query")
    if type(amount) is not int or amount <= 0:
        raise ValueError("Query counter placement requires a positive integer amount")
    if relation not in _ALLOWED_RELATIONS:
        raise ValueError(f"Unsupported query counter relation: {relation!r}")
    norm_counter = normalized_counter_name(counter)
    return {
        "op": QUERY_COUNTER_OP,
        "query": query.to_dict(),
        "counter": norm_counter,
        "amount": amount,
        "source": "$source",
        "relation": relation,
        QUERY_COUNTER_FIELD: 1,
    }


def query_toughness_counter_placement_effect(
    query: ObjectQuerySpec,
    *,
    counter: str,
    relation: str,
    exclude_source: bool,
) -> dict[str, Any]:
    if query.zones != ("battlefield",) or query.controller is not None or query.excluded_controllers:
        raise ValueError("Query counter placement must be an unbound battlefield query")
    if relation not in _ALLOWED_RELATIONS:
        raise ValueError(f"Unsupported query counter relation: {relation!r}")
    if type(exclude_source) is not bool:
        raise ValueError("Query counter placement exclude_source must be boolean")
    norm_counter = normalized_counter_name(counter)
    return {
        "op": QUERY_COUNTER_OP,
        "query": query.to_dict(),
        "counter": norm_counter,
        "source": "$source",
        "relation": relation,
        "per_object_characteristic": "toughness",
        "exclude_source": exclude_source,
        QUERY_COUNTER_FIELD: 2,
    }


def attacked_creatures_effect():
    base = query_counter_placement_effect(
        ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
        counter="+1/+1", amount=1, relation="any",
    )
    return {**base, QUERY_COUNTER_FIELD: 3}


def validate_query_counter_placement(
    effect: Mapping[str, Any],
    *,
    materialized: bool = False,
) -> tuple[ObjectQuerySpec, str, int | None, str]:
    if not isinstance(effect, Mapping):
        raise ValueError("Query counter placement descriptor is malformed")
    keys = set(effect) - {"_replacement_selections", "_runtime_source", "reason"}
    version = effect.get(QUERY_COUNTER_FIELD)
    source = effect.get("source")
    valid_source = (
        (source == "$source" or (type(source) is str and bool(source) and not source.startswith("$")))
        if materialized else source == "$source"
    )
    if (effect.get("op") != QUERY_COUNTER_OP
            or not valid_source
            or type(version) is not int):
        raise ValueError("Query counter placement descriptor is malformed")
    if version == 2:
        if (keys != _TOUGHNESS_EFFECT_KEYS
                or effect.get("per_object_characteristic") != "toughness"
                or type(effect.get("exclude_source")) is not bool):
            raise ValueError("Query toughness counter placement descriptor is malformed")
        raw_query = effect.get("query")
        counter = effect.get("counter")
        relation = effect.get("relation")
        if (not isinstance(raw_query, Mapping) or type(counter) is not str
                or relation not in _ALLOWED_RELATIONS):
            raise ValueError("Query counter placement fields are invalid")
        query = ObjectQuerySpec.from_dict(raw_query)
        if query.zones != ("battlefield",) or query.controller is not None or query.excluded_controllers:
            raise ValueError("Query counter placement query must be unbound battlefield scope")
        norm_counter = normalized_counter_name(counter)
        if norm_counter != counter:
            raise ValueError("Query counter name must be canonical")
        return query, norm_counter, None, relation
    if version == 3:
        from ..replacement.immutable import FrozenMap

        expected = {**attacked_creatures_effect(), "source": source}
        if (type(effect.get("amount")) is not int
                or FrozenMap({key: effect[key] for key in keys}) != FrozenMap(expected)):
            raise ValueError("Attacker counter placement requires the original current creature set")
    elif keys != _EFFECT_KEYS or version != 1:
        raise ValueError("Query counter placement descriptor is malformed")
    raw_query = effect.get("query")
    counter = effect.get("counter")
    amount = effect.get("amount")
    relation = effect.get("relation")
    if (not isinstance(raw_query, Mapping) or type(counter) is not str
            or type(amount) is not int or amount <= 0 or relation not in _ALLOWED_RELATIONS):
        raise ValueError("Query counter placement fields are invalid")
    query = ObjectQuerySpec.from_dict(raw_query)
    if query.zones != ("battlefield",) or query.controller is not None or query.excluded_controllers:
        raise ValueError("Query counter placement query must be unbound battlefield scope")
    norm_counter = normalized_counter_name(counter)
    if norm_counter != counter:
        raise ValueError("Query counter name must be canonical")
    return query, norm_counter, amount, relation


def query_counter_placement_node_capabilities(*, effects, target_schema, mechanic_ids) -> tuple[str, ...]:
    if target_schema is not None or len(effects) != 1:
        return ()
    effect = effects[0]
    if not isinstance(effect, Mapping) or QUERY_COUNTER_FIELD not in effect:
        return ()
    mechanics = {str(value).casefold() for value in mechanic_ids}
    if "cr-122-counters" not in mechanics:
        return ()
    try:
        validate_query_counter_placement(effect)
    except (TypeError, ValueError):
        return ()
    if effect[QUERY_COUNTER_FIELD] == 3:
        from .invasion_of_gobakhan import END_STEP_DEPENDENCIES
        return END_STEP_DEPENDENCIES
    return QUERY_COUNTER_CAPABILITIES


def query_counter_placement_template(text: str):
    normalized = " ".join(text.strip().split())
    toughness_match = _TOUGHNESS_PATTERN.fullmatch(normalized)
    if toughness_match is not None:
        query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))
        return (
            QUERY_COUNTER_TEMPLATE,
            (query_toughness_counter_placement_effect(
                query,
                counter=toughness_match["counter"],
                relation="controller",
                exclude_source=bool(toughness_match["other"]),
            ),),
            None,
            ("cr-122-counters",),
        )
    match = _PATTERN.fullmatch(normalized)
    if match is None:
        return None
    raw_count = match["count"].casefold()
    amount = _WORDS[raw_count] if raw_count in _WORDS else int(raw_count)
    if amount <= 0:
        return None
    relation = "controller" if match["relation"].casefold().startswith("you ") else "opponents"
    query = ObjectQuerySpec(
        zones=("battlefield",),
        types_all=("creature",),
        state_predicate=PermanentStatePredicateSpec(modified=True),
    )
    return (
        QUERY_COUNTER_TEMPLATE,
        (query_counter_placement_effect(query, counter=match["counter"], amount=amount, relation=relation),),
        None,
        ("cr-122-counters",),
    )


def apply_query_counter_placement(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> list[str]:
    from ..continuous_effect_state import matching_battlefield_objects
    from ..counter_placement import CounterPlacementError, place_counters_on_refs
    from ..errors import GameRuleError

    if operation != QUERY_COUNTER_OP:
        raise GameRuleError("Query counter placement requires counter_all_subtype")
    try:
        query, counter, amount, relation = validate_query_counter_placement(effect, materialized=True)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    if relation == "controller":
        bound_query = replace(query, controller=actor)
    elif relation == "opponents":
        bound_query = replace(query, excluded_controllers=(actor,))
    else:
        bound_query = query
    members = matching_battlefield_objects(host, bound_query)
    if effect[QUERY_COUNTER_FIELD] == 3:
        from ..turn_history import current_turn_history_events

        attacked = {row.object_incarnation for row in current_turn_history_events(
            host.state.turn_history, turn_sequence=host.state.turn_sequence, kind="creature_attacked",
        )}
        members = tuple(card for card in members if card.logical_object_id in attacked)
    refs = tuple(card.ref for card in members)
    if not refs:
        return []
    source_ref = str(effect.get("source") or "") or None
    selections = tuple(effect.get("_replacement_selections") or ())
    if amount is None:
        from ..object_query import exact_numeric_characteristic

        excluded_id = None
        if effect.get("exclude_source"):
            if source_ref is not None:
                source_card = host.state.cards_by_ref.get(source_ref) if hasattr(host.state, "cards_by_ref") else None
                if source_card is None:
                    for candidate in host.state.cards.values():
                        if candidate.ref == source_ref:
                            source_card = candidate
                            break
                if source_card is not None:
                    excluded_id = source_card.object_id
        placements: list[tuple[str, int]] = []
        for card in matching_battlefield_objects(host, bound_query):
            if excluded_id is not None and card.object_id == excluded_id:
                continue
            effective = host._effective_card_data(card)
            toughness = exact_numeric_characteristic(card, effective, "toughness")
            if toughness is not None and toughness > 0:
                placements.append((card.ref, toughness))
        placed: list[str] = []
        for ref, toughness in placements:
            try:
                results = place_counters_on_refs(
                    host,
                    actor=actor,
                    object_refs=(ref,),
                    counter_name=counter,
                    amount=toughness,
                    selections=selections,
                    reason=reason,
                    source_ref=source_ref,
                )
            except CounterPlacementError as exc:
                raise GameRuleError(str(exc)) from exc
            placed.extend(host.state.cards[result.object_id].ref for result in results)
        return placed
    try:
        results = place_counters_on_refs(
            host,
            actor=actor,
            object_refs=refs,
            counter_name=counter,
            amount=amount,
            selections=selections,
            reason=reason,
            source_ref=source_ref,
        )
    except CounterPlacementError as exc:
        raise GameRuleError(str(exc)) from exc
    return [host.state.cards[result.object_id].ref for result in results]


__all__ = [
    "QUERY_COUNTER_CAPABILITIES",
    "QUERY_COUNTER_FIELD",
    "QUERY_COUNTER_OP",
    "QUERY_COUNTER_TEMPLATE",
    "apply_query_counter_placement",
    "query_counter_placement_effect",
    "query_counter_placement_node_capabilities",
    "query_counter_placement_template",
    "validate_query_counter_placement",
]
