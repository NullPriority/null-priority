"""Neutral compiler template for graveyard upkeep die-roll self-return triggers."""

from __future__ import annotations

from typing import Any

from ..rules.graveyard_upkeep_die_roll import (
    ACTIVE_ZONE,
    EVENT,
    GraveyardUpkeepDieRollSpec,
    SUPPORTED_DIE_SIDES,
    TEMPLATE,
    UPKEEP_COVERAGE,
    graveyard_upkeep_die_roll_condition,
)
from ..rules.source_references import SourceReferenceSpec
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate
from .gated_node import build_gated_triggered_node


_WORD_TO_SIDES: dict[str, int] = {
    "four": 4,
    "six": 6,
    "eight": 8,
    "ten": 10,
    "twelve": 12,
    "twenty": 20,
}

_FULL_PATTERN = re.compile(
    r"At the beginning of your upkeep, "
    r"if (?P<check_source>.+?) is in your graveyard, "
    r"roll a (?P<die>d(?:4|6|8|10|12|20)|(?:four|six|eight|ten|twelve|twenty)-sided die)\. "
    r"If the result is (?P<result>[1-9][0-9]*), "
    r"return (?P<return_source>.+?) from your graveyard to "
    r"(?P<destination>the battlefield|your hand)"
    r"(?P<tapped> tapped)?\.?",
    re.IGNORECASE,
)

_TRAILING_REMINDER_RE = re.compile(r"\s*\([^()]+\)\s*$")


def _normalize(text: str) -> str:
    collapsed = " ".join(text.strip().replace("\u2019", "'").split())
    if not collapsed:
        return ""
    stripped = _TRAILING_REMINDER_RE.sub("", collapsed).strip()
    if "(" in stripped or ")" in stripped:
        return ""
    return stripped


def parse_die_sides_phrase(phrase: str) -> int | None:
    """Parse a closed die descriptor (``'four-sided die'`` or ``'d4'``)."""
    if type(phrase) is not str:
        return None
    normalized = " ".join(phrase.strip().casefold().split())
    if normalized.startswith("d") and normalized[1:].isdigit():
        sides = int(normalized[1:])
        return sides if sides in SUPPORTED_DIE_SIDES else None
    if normalized.endswith("-sided die"):
        word = normalized[: -len("-sided die")]
        sides = _WORD_TO_SIDES.get(word)
        return sides if sides in SUPPORTED_DIE_SIDES else None
    return None


def _matches_self_reference(phrase: str, *, card_name: str | None) -> bool:
    normalized = " ".join(phrase.strip().split())
    if not normalized:
        return False
    lowered = normalized.casefold()
    if lowered in {"this card", "this creature"}:
        return True
    if not card_name:
        return False
    return SourceReferenceSpec(card_name).matches(normalized)


def _match_spec(text: str, *, card_name: str | None) -> GraveyardUpkeepDieRollSpec | None:
    if type(text) is not str:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _FULL_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    if not _matches_self_reference(match["check_source"], card_name=card_name):
        return None
    if not _matches_self_reference(match["return_source"], card_name=card_name):
        return None
    sides = parse_die_sides_phrase(match["die"])
    if sides is None:
        return None
    result_raw = match["result"]
    if not result_raw.isdigit():
        return None
    target_result = int(result_raw)
    if not 1 <= target_result <= sides:
        return None
    raw_dest = match["destination"].casefold()
    if raw_dest == "the battlefield":
        destination = "battlefield"
    elif raw_dest == "your hand":
        destination = "hand"
    else:
        return None
    tapped = match["tapped"] is not None
    if destination == "hand" and tapped:
        return None
    try:
        return GraveyardUpkeepDieRollSpec(
            sides=sides,
            target_results=(target_result,),
            destination=destination,
            tapped=tapped,
        )
    except ValueError:
        return None


def graveyard_upkeep_die_roll_template(
    text: str,
    *,
    card_name: str | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the exact graveyard upkeep die-roll self-return trigger text.

    Strictly fails closed on missing intervening-if clauses, optional ``you may``
    wording, unsupported die sizes, out-of-range target results, mismatched or
    non-self references, tapped hand returns, altered zones, or extra clauses.
    """
    spec = _match_spec(text, card_name=card_name)
    if spec is None:
        return None
    return (TEMPLATE, (spec.to_effect_dict(),), None, spec.mechanics)


def graveyard_upkeep_die_roll_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: Any,
    card_name: str | None,
    capability_registry: Any,
    capability_profile: str | None,
    residuals: list[Any],
) -> Any | None:
    """Build the capability-gated graveyard upkeep triggered OracleNode."""
    spec = _match_spec(material_line, card_name=card_name)
    if spec is None:
        return None
    return build_gated_triggered_node(
        node_id=node_id,
        line=line,
        span=span,
        dependencies=spec.dependencies,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        event=EVENT,
        active_zone=ACTIVE_ZONE,
        event_condition=graveyard_upkeep_die_roll_condition(),
        reason=(
            "Graveyard upkeep die-roll self-return requires its owner upkeep trigger, "
            "intervening-if check, die roll authority, and canonical self-move"
        ),
        template_id=TEMPLATE,
        effects=(spec.to_effect_dict(),),
        mechanics=spec.mechanics,
        runtime_coverage=UPKEEP_COVERAGE,
    )


__all__ = [
    "graveyard_upkeep_die_roll_node",
    "graveyard_upkeep_die_roll_template",
    "parse_die_sides_phrase",
]
