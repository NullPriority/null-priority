from __future__ import annotations

"""Fixed resolution-locked public characteristic-set grammar."""

from dataclasses import replace
from . import regex_working_set as re
from typing import Any, Mapping

from ..object_predicate import ObjectQuerySpec
from ..rules.same_name_creature_modifiers import (
    SAME_NAME_STAT_MECHANICS, SameNameCreatureStats, same_name_stat_target_schema,
)
from ..rules.target_player_stat_untap import (
    CONTROLLER_SUBTYPE_STAT_UNTAP_MECHANICS, TARGET_PLAYER_STAT_UNTAP_MECHANICS,
    CONTROLLER_COUNTER_UNTAP_MECHANICS, ControllerCreatureCounterUntapSpec,
    ControllerCreatureStatUntapSpec, ControllerSubtypeStatUntapSpec, TargetPlayerStatUntapSpec,
    target_player_stat_untap_schema,
)
from ..target_numeric import TargetNumericCharacteristic, TargetNumericCharacteristicSpec, TargetNumericComparison
from .continuous_templates import controlled_characteristic_until_end_of_turn_effect
from .fixed_resolution_characteristic_queries import (
    CONTROLLED_FLYING_CREATURES_QUERY, fixed_resolution_characteristic_query_is_closed,
)
from .public_state_queries import (
    fixed_characteristic_battlefield_query_subject,
)


FIXED_PUBLIC_CHARACTERISTIC_SET_TEMPLATE_ID = (
    "modify-public-creature-set-fixed-characteristics-eot-v1"
)
_TRAILING_REMINDER = re.compile(r"\s*\([^()]*(?:\([^()]*\)[^()]*)*\)\s*$")
_PUBLIC_CREATURE_SET = re.compile(
    r"^(?P<subject>.+?) "
    r"(?P<verb>get|gets|gain|gains) (?P<result>.+)$",
    re.IGNORECASE,
)
_TARGET_PLAYER_STAT_UNTAP = re.compile(
    r"Creatures target player controls get (?P<p>[+-][0-9]+)/(?P<t>[+-][0-9]+) until end of turn\. Untap them\.",
    re.IGNORECASE,
)
_CONTROLLER_SUBTYPE_STAT_UNTAP = re.compile(
    r"(?P<subject>.+?) you control get (?P<p>[+-][0-9]+)/(?P<t>[+-][0-9]+) until end of turn\. (?:Then )?untap (?:them|those creatures)\.",
    re.IGNORECASE,
)
_CONTROLLER_CREATURE_COUNTER_UNTAP = re.compile(
    r"Put a (?P<counter>\+1/\+1|charge) counter on each creature you control\. "
    r"(?:Then )?untap (?:them|those creatures)\.",
    re.IGNORECASE,
)
_SAME_NAME_CREATURE_STATS = re.compile(
    r"Target creature and all other creatures with the same name as that creature "
    r"get (?P<power>[+-][0-9]+)/(?P<toughness>[+-][0-9]+) until end of turn\.",
    re.IGNORECASE,
)
_PLAYER_TARGET_SCHEMA = {
    "zones": ["player"],
    "categories": ["player"],
    "player_relation": "any",
    "count": 1,
}


def _until_end_of_turn_body(text: str) -> str | None:
    normalized = _TRAILING_REMINDER.sub("", text.strip()).strip()
    prefix = re.fullmatch(
        r"Until end of turn, (?P<body>.+?)\.?",
        normalized,
        re.IGNORECASE,
    )
    suffix = re.fullmatch(
        r"(?P<body>.+?) until end of turn\.?",
        normalized,
        re.IGNORECASE,
    )
    match = prefix or suffix
    return match.group("body").rstrip(".") if match is not None else None


def _public_query(
    subject: str,
) -> tuple[ObjectQuerySpec, Mapping[str, Any] | None] | None:
    normalized = " ".join(subject.casefold().split())
    each = re.fullmatch(r"each (?P<subject>.+?) you don't control", normalized)
    if each is not None:
        subject = 'each ' + each['subject'] + ' your opponents control'
        normalized = subject
    if normalized == "creatures target player controls":
        return (
            ObjectQuerySpec(
                zones=("battlefield",),
                controller="$target.0",
                types_all=("creature",),
            ),
            dict(_PLAYER_TARGET_SCHEMA),
        )
    numeric = re.fullmatch(r'(?P<subject>.+?) with (?P<stat>power|toughness) (?P<amount>[0-9]+) or (?P<comparison>greater|less)', subject, re.IGNORECASE)
    parsed = fixed_characteristic_battlefield_query_subject(numeric['subject'] if numeric else subject)
    if parsed is None:
        return None
    relation, predicate, exclude_source = parsed
    if numeric:
        if 'creature' not in predicate.types_all:
            return None
        predicate = replace(predicate, numeric_characteristic=TargetNumericCharacteristicSpec(
            TargetNumericCharacteristic(numeric['stat'].casefold()),
            TargetNumericComparison.AT_LEAST if numeric['comparison'].casefold() == 'greater' else TargetNumericComparison.AT_MOST,
            int(numeric['amount'])))
    if not (
        "creature" in predicate.types_all
        or (not predicate.types_all and (predicate.subtypes_all or predicate.subtypes_any))
    ):
        return None
    query = predicate
    if relation == "source_controller":
        query = replace(query, controller="$controller")
    elif relation == "source_opponents":
        query = replace(
            query,
            excluded_controllers=("$controller",),
        )
    elif relation != "any":
        return None
    if exclude_source:
        query = replace(query, exclude_ref="$source")
    if (query != CONTROLLED_FLYING_CREATURES_QUERY
            and not fixed_resolution_characteristic_query_is_closed(query, target_schema=None)):
        return None
    return query, None


def _keyword_before_stat_grant(oracle_line: str) -> str:
    """Reorder one whole result before the existing closed keyword validator."""
    body = _until_end_of_turn_body(oracle_line)
    match = _PUBLIC_CREATURE_SET.fullmatch(body or '')
    if match is None or match['verb'].casefold() not in {'gain', 'gains'}:
        return oracle_line
    parts = re.fullmatch(
        r'(?P<keywords>.+?) and gets? (?P<power>[+-]\d+)/(?P<toughness>[+-]\d+)',
        match['result'], re.I,
    )
    if parts is None:
        return oracle_line
    return (match['subject']+' get '+parts['power']+'/'+parts['toughness']+' and gain '
            +parts['keywords']+' until end of turn.')


def _same_name_creature_stat_template(oracle_line: str):
    match = _SAME_NAME_CREATURE_STATS.fullmatch(oracle_line.strip())
    if match is None:
        return None
    power, toughness = int(match["power"]), int(match["toughness"])
    if not (power or toughness):
        return None
    spec = SameNameCreatureStats(power, toughness)
    return ("modify-same-name-creature-stats-eot-v1", (spec.to_effect(),),
            same_name_stat_target_schema(), SAME_NAME_STAT_MECHANICS)


def controller_subtype_stat_untap_template(oracle_line: str):
    match = _CONTROLLER_SUBTYPE_STAT_UNTAP.fullmatch(" ".join(oracle_line.split()))
    if match is None:
        return None
    query_result = _public_query(match["subject"] + " you control")
    if query_result is None:
        return None
    query, targets = query_result
    if targets is None and query == ObjectQuerySpec(
        zones=("battlefield",), controller="$controller", types_all=("creature",),
    ):
        try:
            stats = ControllerCreatureStatUntapSpec(int(match["p"]), int(match["t"]))
        except ValueError:
            return None
        return ("controller-creature-stats-then-untap-v1", (stats.to_effect(),), None,
                CONTROLLER_SUBTYPE_STAT_UNTAP_MECHANICS)
    if targets is not None or query != ObjectQuerySpec(
        zones=("battlefield",), controller="$controller", subtypes_any=query.subtypes_any,
    ):
        return None
    try:
        spec = ControllerSubtypeStatUntapSpec(
            int(match["p"]), int(match["t"]), tuple(sorted(query.subtypes_any)),
        )
    except ValueError:
        return None
    return ("controller-subtype-stats-then-untap-v1", (spec.to_effect(),), None,
            CONTROLLER_SUBTYPE_STAT_UNTAP_MECHANICS)


def controller_creature_counter_untap_template(oracle_line: str):
    match = _CONTROLLER_CREATURE_COUNTER_UNTAP.fullmatch(" ".join(oracle_line.split()))
    if match is None:
        return None
    spec = ControllerCreatureCounterUntapSpec(match["counter"].casefold())
    return ("controller-creature-counter-then-untap-v1", (spec.to_effect(),), None,
            CONTROLLER_COUNTER_UNTAP_MECHANICS)


def fixed_public_characteristic_set_effect_template(
    oracle_line: str,
) -> tuple[
    str,
    tuple[Mapping[str, Any], ...],
    Mapping[str, Any] | None,
    tuple[str, ...],
] | None:
    """Lower one closed creature/subtype set and lock it at resolution."""

    if stat_untap := _TARGET_PLAYER_STAT_UNTAP.fullmatch(" ".join(oracle_line.split())):
        power, toughness = int(stat_untap["p"]), int(stat_untap["t"])
        if not (power or toughness):
            return None
        return (FIXED_PUBLIC_CHARACTERISTIC_SET_TEMPLATE_ID, (TargetPlayerStatUntapSpec(power, toughness).to_effect(),),
                target_player_stat_untap_schema(), TARGET_PLAYER_STAT_UNTAP_MECHANICS)
    if same_name := _same_name_creature_stat_template(oracle_line):
        return same_name
    oracle_line = _keyword_before_stat_grant(oracle_line)
    controlled = controlled_characteristic_until_end_of_turn_effect(oracle_line)
    if controlled is not None:
        template_id, effects, mechanics = controlled
        return template_id, effects, None, mechanics
    body = _until_end_of_turn_body(oracle_line)
    match = _PUBLIC_CREATURE_SET.fullmatch(body or "")
    if match is None:
        return None
    verb = (
        "get"
        if match.group("verb").casefold() in {"get", "gets"}
        else "gain"
    )
    result = match.group('result')
    combined = re.fullmatch(r'(?P<stats>[+-]\d+/[+-]\d+) and gains (?P<keywords>.+)', result, re.I)
    if combined is not None:
        result = combined['stats'] + ' and gain ' + combined['keywords']
    represented = controlled_characteristic_until_end_of_turn_effect(
        f"Creatures you control {verb} {result} until end of turn."
    )
    if represented is None:
        return None
    _template_id, effects, mechanics = represented
    query_result = _public_query(match.group("subject"))
    if query_result is None:
        return None
    query, target_schema = query_result
    effect = {
        **dict(effects[0]),
        "predicate": query.to_dict(),
    }
    if query == CONTROLLED_FLYING_CREATURES_QUERY and (
        set(effect) != {"op", "predicate", "power", "toughness"}
        or not (effect["power"] or effect["toughness"])
    ):
        return None
    return (
        FIXED_PUBLIC_CHARACTERISTIC_SET_TEMPLATE_ID,
        (effect,),
        target_schema,
        tuple(
            sorted(
                {
                    *mechanics,
                    *({"cr-115-targets"} if target_schema is not None else set()),
                }
            )
        ),
    )


__all__ = [
    "FIXED_PUBLIC_CHARACTERISTIC_SET_TEMPLATE_ID",
    "fixed_public_characteristic_set_effect_template",
]
