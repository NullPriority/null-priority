"""Neutral compiler templates for opponent ability sweeps and alternate P/T pumps.

Matches only the exact closed wordings:
- ``Counter all abilities your opponents control.``
- ``Target creature gets +N/-N or -N/+N until end of turn.`` (positive integer
  ``N`` in ``1..99``, strictly symmetric opposites)

All unsupported, partial, asymmetric, optional, or extended wordings fail closed
by returning ``None``.
"""

from __future__ import annotations

from typing import Any

from . import regex_working_set as re
from ..face_up_effect_model import TURN_FACE_UP_EVENT
from ..rules.alternate_pt_pump import (
    ALTERNATE_PT_PUMP_MECHANIC,
    ALTERNATE_PT_PUMP_TEMPLATE,
    alternate_pt_pump_effect,
    alternate_pt_target_schema,
)
from ..rules.opponent_ability_sweep import (
    OPPONENT_ABILITY_SWEEP_MECHANIC,
    OPPONENT_ABILITY_SWEEP_TEMPLATE,
    opponent_ability_sweep_effect,
)

TemplateResult = tuple[str, tuple[dict[str, Any], ...], dict[str, Any] | None, tuple[str, ...]]

_OPPONENT_ABILITY_SWEEP_RE = re.compile(
    r"^counter all abilities your opponents control\.$",
    re.IGNORECASE,
)

_ALTERNATE_PT_PUMP_RE = re.compile(
    r"^target creature gets "
    r"\+(?P<pos_p>[1-9]\d*)/-(?P<pos_t>[1-9]\d*) "
    r"or "
    r"-(?P<neg_p>[1-9]\d*)/\+(?P<neg_t>[1-9]\d*) "
    r"until end of turn\.$",
    re.IGNORECASE,
)


def _normalize_clause(text: str) -> str:
    return " ".join(text.replace("\u2019", "'").split())


def opponent_ability_sweep_template(text: str) -> TemplateResult | None:
    """Compile ``Counter all abilities your opponents control.`` strictly."""
    if not isinstance(text, str):
        return None
    normalized = _normalize_clause(text)
    if _OPPONENT_ABILITY_SWEEP_RE.fullmatch(normalized) is None:
        return None
    return (
        OPPONENT_ABILITY_SWEEP_TEMPLATE,
        (opponent_ability_sweep_effect(),),
        None,
        (
            OPPONENT_ABILITY_SWEEP_MECHANIC,
            "cr-608-resolving-spells-and-abilities",
            "cr-701-counter",
        ),
    )


def alternate_pt_pump_template(text: str) -> TemplateResult | None:
    """Compile ``Target creature gets +N/-N or -N/+N until end of turn.`` strictly."""
    if not isinstance(text, str):
        return None
    normalized = _normalize_clause(text)
    match = _ALTERNATE_PT_PUMP_RE.fullmatch(normalized)
    if match is None:
        return None
    pos_p = int(match.group("pos_p"))
    pos_t = int(match.group("pos_t"))
    neg_p = int(match.group("neg_p"))
    neg_t = int(match.group("neg_t"))
    if not (pos_p == pos_t == neg_p == neg_t):
        return None
    if not 1 <= pos_p <= 99:
        return None
    return (
        ALTERNATE_PT_PUMP_TEMPLATE,
        (alternate_pt_pump_effect(pos_p),),
        alternate_pt_target_schema(),
        (
            ALTERNATE_PT_PUMP_MECHANIC,
            "cr-115-targets",
            "cr-611-continuous-effects",
        ),
    )


def turned_face_up_stack_or_choice_pump_template(body: str) -> TemplateResult | None:
    """Try both neutral templates against a turned-face-up trigger body."""
    if (sweep := opponent_ability_sweep_template(body)) is not None:
        return sweep
    if (pump := alternate_pt_pump_template(body)) is not None:
        return pump
    return None


def bound_source_turned_face_up_stack_or_choice_pump_result(
    binding: Any,
    body: str,
) -> tuple[TemplateResult, bool] | None:
    """Coordinator hook for ``source_turned_face_up`` bindings."""
    if (
        getattr(getattr(binding, "event", None), "value", None) != TURN_FACE_UP_EVENT
        or getattr(binding, "variant", None) != "source_turned_face_up"
        or body != getattr(binding, "body", None)
    ):
        return None
    matched = turned_face_up_stack_or_choice_pump_template(body)
    if matched is None:
        return None
    return matched, True


__all__ = [
    "alternate_pt_pump_template",
    "bound_source_turned_face_up_stack_or_choice_pump_result",
    "opponent_ability_sweep_template",
    "turned_face_up_stack_or_choice_pump_template",
]
