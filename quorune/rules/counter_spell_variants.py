"""Domain helpers for colored target-reduction, opponent Overload, and ETB MV counters.

Covers three neutral counter-spell variant shapes:
- Colored self-target cost reduction for instant or sorcery spell targets (CR 601.2f, 202.3).
- Opponent-only counter spell with fixed Overload alongside intrinsic counter
  prohibition (CR 702.96a, 115.1a).
- ETB counter target spell followed by X +1/+1 counters on source where X is that
  spell's mana value (CR 608.2b, 608.2h, 202.3e, 122.1a).

Reuses existing repository primitives (`mana_cost_to_vector`,
`overloaded_rules_text`, `FixedManaOverloadSpec`, `overload_body_fingerprint`,
`captured_stack_target_mana_value`, `is_uncounterable`) with zero new capabilities.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import re
from typing import Any

from ..overload_model import (
    FixedManaOverloadSpec,
    overload_body_fingerprint,
    overloaded_rules_text,
)
from ..semantic_runtime.stack_item_queries import is_uncounterable
from ..util import mana_cost_to_vector
from .stack_controller_payment_cost import _target_spell_mana_value

COUNTER_SPELL_VARIANT_DEPENDENCIES: tuple[str, ...] = (
    "casting.alternative_cost.overload_fixed_mana",
    "casting.cost.self_target_generic_reduction",
    "casting.cost.targeted_fixed_generic",
    "counter.producer.fixed_effect",
    "stack.counter.controller_followup",
    "stack.counter.effect",
    "stack.counter.mana_value_followup",
    "stack.counter.prohibition.intrinsic",
    "target.revalidate_resolution",
)

SOURCE_PLUS_ONE_COUNTERS_RESULT = "source_plus_one_counters"

OPPONENT_SPELL_TARGET_SCHEMA: dict[str, Any] = {
    "zones": ["stack"],
    "categories": ["spell"],
    "controller_relation": "opponent",
    "source_exclusion": True,
    "count": 1,
}

_COLORED_TARGET_REDUCTION_RE = re.compile(
    r"^This spell costs (?P<cost>(?:\{(?:[1-9]\d*|[WUBRGC])\})+) "
    r"less to cast if it targets (?P<subject>.+?)\.?$",
    re.IGNORECASE,
)
_FIXED_OVERLOAD_LINE_RE = re.compile(
    r"^Overload (?P<cost>(?:\{(?:0|[1-9]\d*|[WUBRGC])\})+)\.?$",
    re.IGNORECASE,
)
_INTRINSIC_UNCOUNTERABLE_RE = re.compile(
    r"^This spell can(?:not|'t) be countered\.?$",
    re.IGNORECASE,
)
_OPPONENT_SPELL_COUNTER_RE = re.compile(
    r"^Counter target spell you don['’]t control\.?$",
    re.IGNORECASE,
)
_ETB_COUNTER_MV_COUNTERS_RE = re.compile(
    r"^When this creature enters, counter target spell\. "
    r"Put X \+1/\+1 counters on this creature, where X is that spell['’]s mana value\.?$",
    re.IGNORECASE,
)

_SUPPORTED_SPELL_SUBJECTS: dict[str, tuple[str, ...]] = {
    "creature spell": ("creature",),
    "instant or sorcery spell": ("instant", "sorcery"),
    "instant spell": ("instant",),
    "sorcery spell": ("sorcery",),
}


def _strip_reminder(line: str) -> str:
    return re.sub(r"\s*\([^()]*\)\s*$", "", line.strip()).strip()


@dataclass(frozen=True, slots=True)
class SelfTargetColoredReductionSpec:
    """Closed fixed-mana (generic and/or colored) reduction for a stack spell target."""

    reduction_requirements: tuple[tuple[str, int], ...]
    types_any: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.reduction_requirements or not self.types_any:
            raise ValueError("Colored target reduction requires nonzero mana and target types")
        keys = [k for k, _ in self.reduction_requirements]
        if len(keys) != len(set(keys)):
            raise ValueError("Duplicate mana component in reduction")
        for key, amount in self.reduction_requirements:
            if key not in {"GENERIC", "W", "U", "B", "R", "G", "C"}:
                raise ValueError(f"Unsupported mana reduction key: {key!r}")
            if type(amount) is not int or amount <= 0:
                raise ValueError("Reduction amounts must be positive integers")

    @property
    def target_schema(self) -> dict[str, Any]:
        return {
            "zones": ["stack"],
            "categories": ["spell"],
            "types_any": list(self.types_any),
            "source_exclusion": True,
            "count": 1,
        }

    def reduction_map(self) -> dict[str, int]:
        return dict(self.reduction_requirements)


def parse_self_target_colored_reduction(text: str) -> SelfTargetColoredReductionSpec | None:
    """Parse one closed fixed-mana self-target reduction clause for stack spells."""
    match = _COLORED_TARGET_REDUCTION_RE.fullmatch(text.strip())
    if match is None:
        return None
    cost_vec, complex_symbols = mana_cost_to_vector(match["cost"].upper())
    if complex_symbols or not any(v > 0 for v in cost_vec.values()):
        return None
    subject = re.sub(r"^(?:a|an)\s+", "", " ".join(match["subject"].casefold().split()))
    types_any = _SUPPORTED_SPELL_SUBJECTS.get(subject)
    if types_any is None:
        return None
    items = tuple(sorted((k, int(v)) for k, v in cost_vec.items() if int(v) > 0))
    return SelfTargetColoredReductionSpec(reduction_requirements=items, types_any=types_any)


def apply_colored_cost_reduction(
    base_cost: Mapping[str, int],
    reduction: Mapping[str, int],
) -> dict[str, int]:
    """Apply fixed generic/colored pip reductions, flooring each component at zero."""
    result = {k: int(v) for k, v in base_cost.items()}
    for key, dec in reduction.items():
        if type(dec) is not int or dec < 0:
            raise ValueError(f"Invalid reduction amount for {key!r}: {dec!r}")
        if key in result:
            result[key] = max(0, result[key] - dec)
    return result


def evaluate_self_target_reduction(
    base_cost_str: str,
    spec: SelfTargetColoredReductionSpec,
    *,
    target_types: Iterable[str],
) -> tuple[dict[str, int], int]:
    """Return (effective_total_cost, printed_mana_value) per CR 601.2f & 202.3."""
    base_vec, complex_symbols = mana_cost_to_vector(base_cost_str.upper())
    if complex_symbols:
        raise ValueError(f"Unsupported complex mana symbols in {base_cost_str!r}")
    printed_mv = sum(int(v) for v in base_vec.values())
    lowered_types = {str(t).casefold() for t in target_types}
    applies = bool(lowered_types & set(spec.types_any))
    effective = (
        apply_colored_cost_reduction(base_vec, spec.reduction_map())
        if applies
        else {k: int(v) for k, v in base_vec.items()}
    )
    return effective, printed_mv


def parse_opponent_counter_overload_face(
    printed_text: str,
    *,
    mana_cost: str,
    face_id: str = "front",
) -> dict[str, Any] | None:
    """Parse an opponent-counter + fixed Overload face with optional intrinsic uncounterable line."""
    if re.search(r"\{[XYZ]\}", mana_cost or "", re.IGNORECASE):
        return None
    raw_lines = [_strip_reminder(line) for line in printed_text.splitlines() if line.strip()]
    intrinsic_uncounterable = False
    other_lines: list[str] = []
    for line in raw_lines:
        if _INTRINSIC_UNCOUNTERABLE_RE.fullmatch(line):
            if intrinsic_uncounterable:
                return None
            intrinsic_uncounterable = True
        else:
            other_lines.append(line)
    if len(other_lines) != 2:
        return None
    cost_lines = [ln for ln in other_lines if _FIXED_OVERLOAD_LINE_RE.fullmatch(ln)]
    if len(cost_lines) != 1:
        return None
    cost_match = _FIXED_OVERLOAD_LINE_RE.fullmatch(cost_lines[0])
    assert cost_match is not None
    overload_vec, complex_symbols = mana_cost_to_vector(cost_match["cost"].upper())
    if complex_symbols:
        return None
    body_line = next(ln for ln in other_lines if ln != cost_lines[0])
    if _OPPONENT_SPELL_COUNTER_RE.fullmatch(body_line) is None:
        return None
    overloaded_body = overloaded_rules_text(body_line)
    if overloaded_body == body_line:
        return None
    normal_effects = ({"op": "counter_stack_target", "stack": "$target.0"},)
    overloaded_effects = (
        {"op": "counter_each_spell", "controller_relation": "opponent"},
    )
    spec = FixedManaOverloadSpec(
        f"{face_id}:overload",
        overload_vec,
        overload_body_fingerprint(normal_effects, OPPONENT_SPELL_TARGET_SCHEMA),
        overload_body_fingerprint(overloaded_effects, None),
    )
    return {
        "intrinsic_uncounterable": intrinsic_uncounterable,
        "normal_body": body_line,
        "overloaded_body": overloaded_body,
        "normal_target_schema": dict(OPPONENT_SPELL_TARGET_SCHEMA),
        "overloaded_target_schema": None,
        "overload_spec": spec,
    }


def select_opponent_counter_targets(
    stack_items: Sequence[Any],
    *,
    caster_seat: str,
    overloaded: bool,
    chosen_target_ref: str | None = None,
    without_paying_mana_cost: bool = False,
) -> tuple[str, ...]:
    """Validate targeting or collect overloaded opponent spell refs per CR 702.96a."""
    if overloaded and without_paying_mana_cost:
        raise ValueError("Cannot pay overload cost when casting without paying mana cost")
    if overloaded:
        if chosen_target_ref is not None:
            raise ValueError("Overloaded spell does not take targets")
        return tuple(
            item.ref
            for item in stack_items
            if getattr(item, "kind", None) in {"spell", "spell_copy"}
            and getattr(item, "controller", None) != caster_seat
        )
    if not chosen_target_ref:
        raise ValueError("Non-overloaded opponent counter spell requires one target spell")
    target = next((it for it in stack_items if getattr(it, "ref", None) == chosen_target_ref), None)
    if target is None or getattr(target, "kind", None) not in {"spell", "spell_copy"}:
        raise ValueError("Target must be a live spell on the stack")
    if getattr(target, "controller", None) == caster_seat:
        raise ValueError("Cannot target a spell you control")
    return (target.ref,)


def resolve_counter_attempt(
    host: Any,
    item: Any,
    *,
    caster_seat: str,
) -> str:
    """Return 'illegal_controller', 'cant_be_countered', or 'countered'."""
    if getattr(item, "controller", None) == caster_seat:
        return "illegal_controller"
    if is_uncounterable(host, item):
        return "cant_be_countered"
    return "countered"


def parse_etb_counter_mana_value_counters(text: str) -> dict[str, Any] | None:
    """Parse an ETB counter-spell + source +1/+1 counters trigger."""
    normalized = " ".join(text.strip().split())
    if _ETB_COUNTER_MV_COUNTERS_RE.fullmatch(normalized) is None:
        return None
    return {
        "op": "resolve_stack_counter_followup",
        "schema_version": 3,
        "stack": "$target.0",
        "result": SOURCE_PLUS_ONE_COUNTERS_RESULT,
        "target_schema": {
            "zones": ["stack"],
            "categories": ["spell"],
            "source_exclusion": True,
            "count": 1,
        },
    }


def resolve_etb_counter_mv_counters_plan(
    host: Any,
    *,
    target_ref: str,
    source_on_battlefield: bool,
) -> dict[str, Any]:
    """Compute resolution outcomes enforcing all three WotC 2021-03-19 rulings.

    - Illegal/missing target: fizzles (countered=False, counters_to_add=0).
    - Legal target that can't be countered: countered=False, counters_to_add=X.
    - Legal counterable target with source off battlefield: countered=True, counters_to_add=0.
    - X spells on the stack use chosen X for mana value via _target_spell_mana_value.
    """
    target = next((it for it in host.state.stack if it.ref == target_ref), None)
    if target is None or getattr(target, "kind", None) not in {"spell", "spell_copy"}:
        return {
            "resolved": False,
            "outcome": "illegal_target",
            "countered": False,
            "mana_value": 0,
            "counters_to_add": 0,
        }
    mv = _target_spell_mana_value(host, target)
    cant_counter = is_uncounterable(host, target)
    return {
        "resolved": True,
        "outcome": "cant_be_countered" if cant_counter else "countered",
        "countered": not cant_counter,
        "mana_value": mv,
        "counters_to_add": mv if source_on_battlefield else 0,
    }


__all__ = [
    "COUNTER_SPELL_VARIANT_DEPENDENCIES",
    "OPPONENT_SPELL_TARGET_SCHEMA",
    "SOURCE_PLUS_ONE_COUNTERS_RESULT",
    "SelfTargetColoredReductionSpec",
    "apply_colored_cost_reduction",
    "evaluate_self_target_reduction",
    "parse_etb_counter_mana_value_counters",
    "parse_opponent_counter_overload_face",
    "parse_self_target_colored_reduction",
    "resolve_counter_attempt",
    "resolve_etb_counter_mv_counters_plan",
    "select_opponent_counter_targets",
]
