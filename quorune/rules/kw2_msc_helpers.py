from __future__ import annotations

"""Typed runtime helpers for KW2 Crew, Storm, and Goad straggler mechanisms.

Covers:
- CR 702.122a / 602.5b: Once-per-turn Crew activation (Luxurious Locomotive)
- CR 702.40a / 113.10 / 611.2a: Granted Storm for instant/sorcery spells
  (Prismari, the Inspiration static grant; Storm, Force of Nature next-spell
  grant; Crackling Spellslinger is already wired in ``p2_wire_sa_71.py``)
- CR 701.15a/b / 115.1: Multi-target "up to N" creature Goad (Sifa Grent)
  without altering ``fixed_goad_effect_template``'s existing negative test.
"""

from collections.abc import Sequence
import re
from typing import Any

from ..errors import GameRuleError

CAP_CREW_ONCE_EACH_TURN = "activation.crew.once_each_turn"
CREW_ONCE_EACH_TURN_DEPS: tuple[str, ...] = (
    CAP_CREW_ONCE_EACH_TURN,
    "activation.crew.fixed_power",
)
CREW_ONCE_PER_TURN_ANNOTATION = "crew_once_each_turn_activated_turn"

CAP_STORM_GRANTED = "trigger.keyword.storm.granted"
STORM_GRANTED_DEPS: tuple[str, ...] = (
    CAP_STORM_GRANTED,
    "trigger.keyword.storm",
    "stack.copy.additional_spell_copy",
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
)
NEXT_SPELL_STORM_ANNOTATION = "kw2_next_instant_sorcery_storm_grants"

CAP_GOAD_MULTI_TARGET_UP_TO = "combat.goad.multi_target_up_to"
GOAD_MULTI_TARGET_UP_TO_DEPS: tuple[str, ...] = (
    CAP_GOAD_MULTI_TARGET_UP_TO,
    "combat.goad.fixed_instruction",
    "target.revalidate_resolution",
)

_CREW_ONCE = re.compile(
    r"^Crew\s+(?P<threshold>0|[1-9]\d*)\.\s+Activate only once each turn\.(?:\s+\(.*\))?$",
    re.IGNORECASE,
)
_UP_TO_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
_GOAD_UP_TO = re.compile(
    r"^Goad up to (?P<count>one|two|three|four|five|[1-9]\d*) target creatures?\.$",
    re.IGNORECASE,
)


# --- CR 702.122a / 602.5b: Crew once each turn ---

def compile_crew_once_each_turn(material_line: str) -> int | None:
    """Return the Crew threshold if the line is ``Crew N. Activate only once each turn.``."""
    if not isinstance(material_line, str):
        return None
    match = _CREW_ONCE.fullmatch(material_line.strip())
    return int(match.group("threshold")) if match is not None else None


def can_activate_crew_once_each_turn(card: Any, *, turn_sequence: int) -> bool:
    """True iff this permanent incarnation has not activated its once-per-turn Crew this turn."""
    if type(turn_sequence) is not int or turn_sequence < 0:
        raise GameRuleError("turn_sequence must be a nonnegative integer")
    recorded = card.annotations.get(CREW_ONCE_PER_TURN_ANNOTATION)
    if not isinstance(recorded, dict):
        return True
    if recorded.get("logical_object_id") != card.logical_object_id:
        return True
    return recorded.get("turn_sequence") != turn_sequence


def record_crew_once_each_turn_activation(card: Any, *, turn_sequence: int) -> None:
    """Mark this permanent incarnation's once-per-turn Crew as used for ``turn_sequence``."""
    if not can_activate_crew_once_each_turn(card, turn_sequence=turn_sequence):
        raise GameRuleError("This Crew ability can be activated only once each turn")
    card.annotations[CREW_ONCE_PER_TURN_ANNOTATION] = {
        "logical_object_id": card.logical_object_id,
        "turn_sequence": turn_sequence,
    }


# --- CR 702.40a: Granted Storm ---

def grant_next_instant_or_sorcery_storm(
    grants_store: dict[str, list[dict[str, Any]]],
    *,
    seat: str,
    turn_sequence: int,
    source_ref: str,
) -> None:
    """Record one pending 'next instant or sorcery spell you cast this turn has storm' grant.

    Per CR 702.40b / Storm rulings, multiple grants stack as separate Storm
    instances on that next instant or sorcery spell!
    """
    if type(turn_sequence) is not int or turn_sequence < 0:
        raise GameRuleError("turn_sequence must be a nonnegative integer")
    entries = grants_store.setdefault(seat, [])
    entries.append({"turn_sequence": turn_sequence, "source_ref": source_ref})


def consume_next_instant_or_sorcery_storm(
    grants_store: dict[str, list[dict[str, Any]]],
    *,
    seat: str,
    turn_sequence: int,
    spell_types: frozenset[str],
) -> int:
    """Consume all active-turn next-spell Storm grants when an instant/sorcery is cast.

    Returns the number of Storm instances granted to the spell (0 for non-instant/sorcery
    or expired turns).
    """
    lowered = {t.casefold() for t in spell_types}
    if not (lowered & {"instant", "sorcery"}):
        return 0
    raw = grants_store.get(seat)
    if not raw:
        return 0
    active = [e for e in raw if e.get("turn_sequence") == turn_sequence]
    grants_store[seat] = []
    return len(active)


def static_storm_grant_applies(
    spell_types: frozenset[str],
    *,
    grantor_count: int,
) -> int:
    """Return granted Storm instances from static instant/sorcery Storm grantors (e.g. Prismari)."""
    if type(grantor_count) is not int or grantor_count < 0:
        raise GameRuleError("grantor_count must be a nonnegative integer")
    lowered = {t.casefold() for t in spell_types}
    if not (lowered & {"instant", "sorcery"}):
        return 0
    return grantor_count


# --- CR 701.15a/b: Multi-target up-to Goad ---

def compile_up_to_goad(material_line: str) -> int | None:
    """Return maximum target count for ``Goad up to N target creatures.``."""
    if not isinstance(material_line, str):
        return None
    match = _GOAD_UP_TO.fullmatch(material_line.strip())
    if match is None:
        return None
    raw = match.group("count").casefold()
    return _UP_TO_WORDS[raw] if raw in _UP_TO_WORDS else int(raw)


def apply_up_to_goad(
    host: Any,
    *,
    actor: str,
    target_refs: Sequence[str],
    maximum: int,
    reason: str = "Goad up to target creatures",
) -> tuple[str, ...]:
    """Validate and apply canonical Goad to 0..``maximum`` distinct creature targets."""
    from ..effect_runtime.state_and_permissions import _apply_goad

    if type(maximum) is not int or maximum < 1:
        raise GameRuleError("Up-to Goad maximum must be a positive integer")
    if len(target_refs) > maximum:
        raise GameRuleError(f"Expected at most {maximum} Goad targets, got {len(target_refs)}")
    if len(set(target_refs)) != len(target_refs):
        raise GameRuleError("Up-to Goad targets must be distinct")
    applied: list[str] = []
    for ref in target_refs:
        _apply_goad(
            host,
            {"op": "goad", "card": ref},
            actor=actor,
            operation="goad",
            reason=reason,
        )
        applied.append(ref)
    return tuple(applied)


__all__ = [
    "CAP_CREW_ONCE_EACH_TURN",
    "CAP_GOAD_MULTI_TARGET_UP_TO",
    "CAP_STORM_GRANTED",
    "CREW_ONCE_EACH_TURN_DEPS",
    "CREW_ONCE_PER_TURN_ANNOTATION",
    "GOAD_MULTI_TARGET_UP_TO_DEPS",
    "NEXT_SPELL_STORM_ANNOTATION",
    "STORM_GRANTED_DEPS",
    "apply_up_to_goad",
    "can_activate_crew_once_each_turn",
    "compile_crew_once_each_turn",
    "compile_up_to_goad",
    "consume_next_instant_or_sorcery_storm",
    "grant_next_instant_or_sorcery_storm",
    "record_crew_once_each_turn_activation",
    "static_storm_grant_applies",
]
