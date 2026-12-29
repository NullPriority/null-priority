"""Neutral owner for activated target-creature regeneration prohibition this turn.

CR 115.1c, 602.2, 608.2, 611.2a, 613.1f, 701.19a/b:
"<cost>: Target creature can't be regenerated this turn."

Reuses the existing trusted ``grant_keyword_until_end_of_turn`` effect op and
``quorune.regeneration.PERMANENT_PROHIBITS_REGENERATION`` ("Can't be regenerated")
so that Layer 6 continuous-effect evaluation feeds directly into
``current_regeneration_sources`` and the shared destruction replacement planner.
Declares zero new capabilities.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..errors import GameRuleError
from ..regeneration import (
    PERMANENT_PROHIBITS_REGENERATION,
    current_regeneration_sources,
)
from ..replacement.immutable import FrozenMap, thaw_value


CAPABILITY = "permanent.destroy.regeneration_prohibition"
CONTINUOUS_CAPABILITY = "continuous.resolution.fixed_characteristics_until_end_of_turn"
PROHIBITION_CAPABILITY = CAPABILITY
TARGET_CAPABILITY = "target.revalidate_resolution"
MECHANIC = "regeneration-prohibition"
TEMPLATE = "activated-target-creature-cant-be-regenerated-this-turn-v1"
OPERATION = "grant_keyword_until_end_of_turn"
KEYWORD = PERMANENT_PROHIBITS_REGENERATION
TARGET_REF = "$target.0"

CORE_MECHANICS: tuple[str, ...] = (
    "cr-115-targets",
    "cr-611-continuous-effects",
    MECHANIC,
)

DEPENDENCIES: tuple[str, ...] = (
    CONTINUOUS_CAPABILITY,
    PROHIBITION_CAPABILITY,
    TARGET_CAPABILITY,
)

_ALLOWED_EFFECT_KEYS = frozenset({"op", "card", "keyword"})
_ALLOWED_SCHEMA_KEYS = frozenset({"zones", "categories", "types_any", "count"})


def activated_cant_be_regenerated_target_schema() -> dict[str, Any]:
    """Return the canonical single-creature battlefield target schema."""
    return {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "types_any": ["creature"],
        "count": 1,
    }


TARGET_SCHEMA: Mapping[str, Any] = FrozenMap(
    activated_cant_be_regenerated_target_schema()
)


def activated_cant_be_regenerated_effect(
    card_ref: str = TARGET_REF,
) -> dict[str, str]:
    """Return the canonical effect descriptor granting regeneration prohibition."""
    if type(card_ref) is not str or not card_ref:
        raise ValueError("card_ref must be a non-empty string")
    return {
        "op": OPERATION,
        "card": card_ref,
        "keyword": KEYWORD,
    }


def _matches_exact_target_schema(target_schema: Any) -> bool:
    if not isinstance(target_schema, Mapping):
        return False
    raw = thaw_value(target_schema)
    if not isinstance(raw, Mapping) or set(raw) != _ALLOWED_SCHEMA_KEYS:
        return False
    expected = activated_cant_be_regenerated_target_schema()
    return (
        raw.get("zones") == expected["zones"]
        and raw.get("categories") == expected["categories"]
        and raw.get("types_any") == expected["types_any"]
        and type(raw.get("count")) is int
        and raw.get("count") == expected["count"]
    )


def is_activated_cant_be_regenerated_effect(
    effect: Any,
    *,
    allow_bound_card: bool = False,
) -> bool:
    """Return True iff ``effect`` is the exact regeneration-prohibition grant."""
    if not isinstance(effect, Mapping):
        return False
    raw = thaw_value(effect)
    if not isinstance(raw, Mapping) or set(raw) != _ALLOWED_EFFECT_KEYS:
        return False
    card_val = raw.get("card")
    if allow_bound_card:
        card_ok = type(card_val) is str and bool(card_val)
    else:
        card_ok = card_val == TARGET_REF
    return (
        card_ok
        and raw.get("op") == OPERATION
        and raw.get("keyword") == KEYWORD
    )


def activated_cant_be_regenerated_dependencies(
    effects: Any,
    *,
    target_schema: Any = None,
) -> tuple[str, ...]:
    """Return the existing trusted capability dependencies for this slice."""
    if not isinstance(effects, (list, tuple)) or len(effects) != 1:
        raise ValueError(
            "Activated regeneration prohibition requires exactly one effect"
        )
    if not is_activated_cant_be_regenerated_effect(effects[0]):
        raise ValueError(
            "Activated regeneration prohibition effect shape is invalid"
        )
    if target_schema is not None and not _matches_exact_target_schema(target_schema):
        raise ValueError(
            "Activated regeneration prohibition target schema is invalid"
        )
    return DEPENDENCIES


def is_activated_cant_be_regenerated_program(program: Any) -> bool:
    """Return True iff ``program`` is a closed program matching this slice."""
    if program is None:
        return False
    effects = getattr(program, "effects", None)
    if not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return False
    if not is_activated_cant_be_regenerated_effect(effects[0]):
        return False
    if getattr(program, "active_zone", None) != "battlefield":
        return False
    if not _matches_exact_target_schema(getattr(program, "target_schema", None)):
        return False
    deps = tuple(getattr(program, "capability_dependencies", ()) or ())
    if not all(dep in deps for dep in DEPENDENCIES):
        return False
    return True


def validate_activated_cant_be_regenerated_target(
    host: Any,
    actor: str,
    target_ref: str,
) -> Any:
    """Validate that ``target_ref`` is a phased-in battlefield creature."""
    if type(actor) is not str or not actor:
        raise GameRuleError("Actor must be a non-empty string")
    if type(target_ref) is not str or not target_ref:
        raise GameRuleError("Target reference must be a non-empty string")
    card = host._resolve_object(actor, target_ref, zones={"battlefield"})
    if card is None or getattr(card, "zone", None) != "battlefield":
        raise GameRuleError("Target must be on the battlefield")
    if bool(getattr(card, "phased_out", False)):
        raise GameRuleError("Phased-out permanent cannot be targeted")
    effective = host._effective_card_data(card, ignore_face_down=False)
    type_line = str(effective.get("type_line") or "")
    card_types = host._type_parts(type_line)[0]
    if "creature" not in card_types:
        raise GameRuleError("Target must be a creature")
    return card


def has_regeneration_prohibition(
    host: Any,
    card: Any,
    data: Mapping[str, Any] | None = None,
) -> bool:
    """Return True iff ``card`` currently has an active regeneration prohibition."""
    effective = (
        data
        if data is not None
        else host._effective_card_data(card, ignore_face_down=False)
    )
    return any(
        source.prohibits
        for source in current_regeneration_sources(host, card, effective)
    )


def apply_activated_cant_be_regenerated(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str = OPERATION,
    reason: str = "activated_cant_be_regenerated",
) -> Any:
    """Apply the regeneration prohibition until end of turn via the shared runtime."""
    if operation != OPERATION:
        raise GameRuleError(
            f"Unsupported operation for regeneration prohibition: {operation!r}"
        )
    if not is_activated_cant_be_regenerated_effect(effect, allow_bound_card=True):
        raise GameRuleError(
            "Activated regeneration prohibition effect is malformed"
        )
    validate_activated_cant_be_regenerated_target(
        host, actor, str(effect["card"])
    )
    from ..effect_runtime.temporary_characteristic_effects import (
        _apply_grant_keyword_until_end_of_turn,
    )

    return _apply_grant_keyword_until_end_of_turn(
        host,
        effect,
        actor=actor,
        operation=operation,
        reason=reason,
    )


__all__ = [
    "CAPABILITY",
    "CONTINUOUS_CAPABILITY",
    "CORE_MECHANICS",
    "DEPENDENCIES",
    "KEYWORD",
    "MECHANIC",
    "OPERATION",
    "PROHIBITION_CAPABILITY",
    "TARGET_REF",
    "TARGET_CAPABILITY",
    "TARGET_SCHEMA",
    "TEMPLATE",
    "activated_cant_be_regenerated_dependencies",
    "activated_cant_be_regenerated_effect",
    "activated_cant_be_regenerated_target_schema",
    "apply_activated_cant_be_regenerated",
    "has_regeneration_prohibition",
    "is_activated_cant_be_regenerated_effect",
    "is_activated_cant_be_regenerated_program",
    "validate_activated_cant_be_regenerated_target",
]
