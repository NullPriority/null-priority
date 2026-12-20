"""Query-scoped Layer 6 temporary keyword grant and removal until end of turn."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
import re
from typing import Any

from ..creature_subtypes import canonical_creature_subtype
from ..object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec

QUERY_TEMP_KEYWORD_FIELD = "query_temporary_keyword"
QUERY_TEMP_KEYWORD_OP = "grant_keyword_until_end_of_turn"
QUERY_TEMP_KEYWORD_TEMPLATE = "query-temporary-keyword-eot-v1"
QUERY_TEMP_KEYWORD_BASE_CAPABILITY = "continuous.resolution.fixed_characteristics_until_end_of_turn"

_ALLOWED_KEYWORDS: dict[str, tuple[str, str]] = {
    "indestructible": ("Indestructible", "permanent.indestructible.ordinary"),
    "flying": ("Flying", "combat.block.flying"),
}
_ALLOWED_RELATIONS = frozenset({"controller", "opponents", "any"})
_ALLOWED_MODES = frozenset({"grant", "lose"})
_EFFECT_KEYS = frozenset({"op", "keyword", "mode", "query", "relation", QUERY_TEMP_KEYWORD_FIELD})

_PATTERN = re.compile(
    r"^(?:each\s+)?(?P<subject>.+?)\s+(?P<verb>gains?|loses?)\s+"
    r"(?P<keyword>indestructible|flying)\s+until\s+end\s+of\s+turn\.?$",
    re.IGNORECASE,
)


def _parse_subject_query(subject: str) -> tuple[ObjectQuerySpec, str] | None:
    text = " ".join(subject.strip().split())
    folded = text.casefold()
    relation = "any"
    if folded.endswith(" your opponents control"):
        text = text[: -len(" your opponents control")].strip()
        relation = "opponents"
    elif folded.endswith(" you control"):
        text = text[: -len(" you control")].strip()
        relation = "controller"
    s = text.casefold()
    if s == "nonland permanents":
        return ObjectQuerySpec(zones=("battlefield",), excluded_types=("land",)), relation
    if s == "legendary permanents":
        return ObjectQuerySpec(zones=("battlefield",), supertypes_all=("legendary",)), relation
    if s == "creatures":
        return ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)), relation
    if s.startswith("attacking ") and relation == "any":
        subtype_raw = text[len("attacking "):].strip()
        subtype = canonical_creature_subtype(subtype_raw)
        if subtype is not None:
            return (
                ObjectQuerySpec(
                    zones=("battlefield",),
                    types_all=("creature",),
                    subtypes_all=(subtype.casefold(),),
                    state_predicate=PermanentStatePredicateSpec(attacking=True),
                ),
                "any",
            )
    return None


def query_temporary_keyword_effect(
    keyword: str,
    mode: str,
    query: ObjectQuerySpec,
    relation: str,
) -> dict[str, Any]:
    canonical = _ALLOWED_KEYWORDS.get(keyword.casefold())
    if canonical is None:
        raise ValueError(f"Unsupported query temporary keyword: {keyword!r}")
    if mode not in _ALLOWED_MODES:
        raise ValueError(f"Unsupported query temporary keyword mode: {mode!r}")
    if relation not in _ALLOWED_RELATIONS:
        raise ValueError(f"Unsupported query temporary keyword relation: {relation!r}")
    if query.zones != ("battlefield",):
        raise ValueError("Query temporary keyword must target battlefield permanents")
    if query.controller is not None or query.excluded_controllers:
        raise ValueError("Query temporary keyword binds controller relation at resolution")
    return {
        "op": QUERY_TEMP_KEYWORD_OP,
        "keyword": canonical[0],
        "mode": mode,
        "query": query.to_dict(),
        "relation": relation,
        QUERY_TEMP_KEYWORD_FIELD: 1,
    }


def validate_query_temporary_keyword(effect: Mapping[str, Any]) -> tuple[str, str, ObjectQuerySpec, str, str]:
    if (not isinstance(effect, Mapping)
            or set(effect) - {"_runtime_source", "reason"} != _EFFECT_KEYS
            or effect.get("op") != QUERY_TEMP_KEYWORD_OP
            or type(effect.get(QUERY_TEMP_KEYWORD_FIELD)) is not int
            or effect[QUERY_TEMP_KEYWORD_FIELD] != 1):
        raise ValueError("Query temporary keyword descriptor is malformed")
    keyword = effect.get("keyword")
    mode = effect.get("mode")
    relation = effect.get("relation")
    raw_query = effect.get("query")
    if not (isinstance(keyword, str) and keyword.casefold() in _ALLOWED_KEYWORDS
            and mode in _ALLOWED_MODES and relation in _ALLOWED_RELATIONS
            and isinstance(raw_query, Mapping)):
        raise ValueError("Query temporary keyword fields are invalid")
    canonical, capability = _ALLOWED_KEYWORDS[keyword.casefold()]
    if keyword != canonical:
        raise ValueError("Query temporary keyword must use canonical casing")
    query = ObjectQuerySpec.from_dict(raw_query)
    if query.zones != ("battlefield",) or query.controller is not None or query.excluded_controllers:
        raise ValueError("Query temporary keyword query must be unbound battlefield scope")
    return canonical, mode, query, relation, capability


def query_temporary_keyword_node_capabilities(*, effects, target_schema, mechanic_ids) -> tuple[str, ...]:
    if target_schema is not None or len(effects) != 1:
        return ()
    effect = effects[0]
    if not isinstance(effect, Mapping) or QUERY_TEMP_KEYWORD_FIELD not in effect:
        return ()
    mechanics = {str(value).casefold() for value in mechanic_ids}
    if "cr-611-continuous-effects" not in mechanics:
        return ()
    try:
        canonical, _mode, _query, _relation, capability = validate_query_temporary_keyword(effect)
    except (TypeError, ValueError):
        return ()
    if canonical.casefold() not in mechanics:
        return ()
    return (QUERY_TEMP_KEYWORD_BASE_CAPABILITY, capability)


def query_temporary_keyword_template(text: str):
    match = _PATTERN.fullmatch(" ".join(text.strip().split()))
    if match is None:
        return None
    parsed = _parse_subject_query(match["subject"])
    if parsed is None:
        return None
    query, relation = parsed
    mode = "grant" if match["verb"].casefold().startswith("gain") else "lose"
    keyword = match["keyword"].casefold()
    effect = query_temporary_keyword_effect(keyword, mode, query, relation)
    return (
        QUERY_TEMP_KEYWORD_TEMPLATE,
        (effect,),
        None,
        ("cr-611-continuous-effects", keyword),
    )


def apply_query_temporary_keyword(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> list[str]:
    from ..continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
    from ..continuous_effect_state import (
        ContinuousEffectStateError,
        create_resolution_continuous_effect,
        matching_battlefield_objects,
        resolution_effect_source,
    )
    from ..errors import GameRuleError
    from ..util import unique_preserving_order

    if operation != QUERY_TEMP_KEYWORD_OP:
        raise GameRuleError("Query temporary keyword requires grant_keyword_until_end_of_turn")
    try:
        keyword, mode, query, relation, _capability = validate_query_temporary_keyword(effect)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    if relation == "controller":
        bound_query = replace(query, controller=actor)
    elif relation == "opponents":
        bound_query = replace(query, excluded_controllers=(actor,))
    else:
        bound_query = query
    candidates = matching_battlefield_objects(host, bound_query)
    if mode == "grant":
        affected = [
            card for card in candidates
            if keyword.casefold() not in host._effective_card_data(card).get("prohibited_keywords", ())
        ]
    else:
        affected = list(candidates)
    if not affected:
        return []
    op_name = "add_ability" if mode == "grant" else "remove_ability"
    if host.state.continuous_effects is not None:
        try:
            create_resolution_continuous_effect(
                host,
                source=resolution_effect_source(host, effect),
                targets=affected,
                layer=Layer.ABILITY,
                sublayer="6",
                operations=(ContinuousOperation(op_name, keyword),),
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            )
        except ContinuousEffectStateError as exc:
            raise GameRuleError(str(exc)) from exc
    elif mode == "grant":
        for card in affected:
            card.temporary_keywords = unique_preserving_order([*card.temporary_keywords, keyword])
    else:
        raise GameRuleError("Temporary keyword removal requires a continuous-effect journal")
    verb = "gained" if mode == "grant" else "lost"
    host._log(
        actor,
        "permanent.keyword",
        f"{len(affected)} permanent(s) {verb} {keyword} until end of turn.",
        {
            "objects": [card.ref for card in affected],
            "keyword": keyword,
            "mode": mode,
            "reason": reason,
        },
        importance=1,
        changed_objects=[card.object_id for card in affected],
    )
    return [card.ref for card in affected]


__all__ = [
    "QUERY_TEMP_KEYWORD_BASE_CAPABILITY",
    "QUERY_TEMP_KEYWORD_FIELD",
    "QUERY_TEMP_KEYWORD_OP",
    "QUERY_TEMP_KEYWORD_TEMPLATE",
    "apply_query_temporary_keyword",
    "query_temporary_keyword_effect",
    "query_temporary_keyword_node_capabilities",
    "query_temporary_keyword_template",
    "validate_query_temporary_keyword",
]
