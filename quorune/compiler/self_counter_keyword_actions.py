from __future__ import annotations

"""Closed lowering for fixed self-counter keyword actions."""

from dataclasses import dataclass
from enum import Enum
from . import regex_working_set as re
from typing import Any, Mapping

from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number


_ACTION = re.compile(
    rf"(?P<action>adapt|monstrosity)\s+"
    rf"(?P<amount>{FIXED_COUNT_PATTERN})\.?",
    re.IGNORECASE,
)


class SelfCounterKeywordAction(str, Enum):
    ADAPT = "adapt"
    MONSTROSITY = "monstrosity"


@dataclass(frozen=True, slots=True)
class FixedSelfCounterKeywordActionTemplate:
    action: SelfCounterKeywordAction
    amount: int

    def __post_init__(self) -> None:
        if not isinstance(self.action, SelfCounterKeywordAction):
            raise ValueError("Self-counter keyword action is unsupported")
        if type(self.amount) is not int or self.amount <= 0:
            raise ValueError(
                "Self-counter keyword actions require a positive fixed amount"
            )

    @property
    def template_id(self) -> str:
        return f"keyword-action-{self.action.value}-fixed-v1"

    @property
    def effects(self) -> tuple[Mapping[str, Any], ...]:
        return (
            {
                "op": "fixed_self_counter_keyword_action",
                "action": self.action.value,
                "amount": self.amount,
                "source": "$source",
            },
        )

    @property
    def mechanics(self) -> tuple[str, ...]:
        return (self.action.value, "cr-122-counters")

    def compiled(
        self,
    ) -> tuple[
        str,
        tuple[Mapping[str, Any], ...],
        None,
        tuple[str, ...],
    ]:
        return self.template_id, self.effects, None, self.mechanics


def fixed_self_counter_keyword_action_template(
    text: str,
) -> FixedSelfCounterKeywordActionTemplate | None:
    """Recognize one complete positive fixed Adapt or Monstrosity action."""

    match = _ACTION.fullmatch(text.strip())
    if match is None:
        return None
    amount = fixed_number(match.group("amount"))
    if amount <= 0:
        return None
    return FixedSelfCounterKeywordActionTemplate(
        action=SelfCounterKeywordAction(match.group("action").casefold()),
        amount=amount,
    )


def zero_monstrosity_effect_template(
    text: str,
) -> tuple[str, tuple[Mapping[str, Any], ...], None, tuple[str, ...]] | None:
    """Lower exact 'Monstrosity 0.' without widening fixed positive templates."""

    if not re.fullmatch(r"Monstrosity\s+(?:0|zero)\.?", text.strip(), re.IGNORECASE):
        return None
    return (
        "keyword-action-monstrosity-zero-v1",
        (
            {
                "op": "fixed_self_counter_keyword_action",
                "action": SelfCounterKeywordAction.MONSTROSITY.value,
                "amount": 0,
                "source": "$source",
            },
        ),
        None,
        (SelfCounterKeywordAction.MONSTROSITY.value, "cr-122-counters"),
    )


def zero_adapt_effect_template(
    text: str,
) -> tuple[str, tuple[Mapping[str, Any], ...], None, tuple[str, ...]] | None:
    """Lower exact 'Adapt 0.' without widening fixed positive templates."""

    if not re.fullmatch(r"Adapt\s+(?:0|zero)\.?", text.strip(), re.IGNORECASE):
        return None
    return (
        "keyword-action-adapt-zero-v1",
        (
            {
                "op": "fixed_self_counter_keyword_action",
                "action": SelfCounterKeywordAction.ADAPT.value,
                "amount": 0,
                "source": "$source",
            },
        ),
        None,
        (SelfCounterKeywordAction.ADAPT.value, "cr-122-counters"),
    )


_VARIABLE_ACTION = re.compile(
    r"(?P<action>adapt|monstrosity)\s+X\.?",
    re.IGNORECASE,
)

_COMPOUND_DRAW_ACTION = re.compile(
    rf"(?P<action>adapt|monstrosity)\s+"
    rf"(?P<amount>X|{FIXED_COUNT_PATTERN})"
    rf",\s+then\s+draw\s+(?P<draw>a|an|{FIXED_COUNT_PATTERN})\s+cards?\.?",
    re.IGNORECASE,
)


def _parse_self_counter_amount(raw: str, *, resolved_x: int | None) -> int | str | None:
    if raw.casefold() == "x":
        if resolved_x is None:
            return "$x"
        if type(resolved_x) is not int or resolved_x < 0:
            raise ValueError("Resolved X for self-counter keyword action must be a nonnegative int")
        return resolved_x
    amount = fixed_number(raw)
    if amount < 0:
        return None
    return amount


def variable_self_counter_keyword_action_template(
    text: str,
    *,
    resolved_x: int | None = None,
) -> tuple[str, tuple[Mapping[str, Any], ...], None, tuple[str, ...]] | None:
    """Lower exact 'Adapt X.' or 'Monstrosity X.' without widening fixed templates."""

    match = _VARIABLE_ACTION.fullmatch(text.strip())
    if match is None:
        return None
    action = SelfCounterKeywordAction(match.group("action").casefold())
    amount = _parse_self_counter_amount("X", resolved_x=resolved_x)
    return (
        f"keyword-action-{action.value}-variable-v1",
        (
            {
                "op": "fixed_self_counter_keyword_action",
                "action": action.value,
                "amount": amount,
                "source": "$source",
            },
        ),
        None,
        (action.value, "cr-122-counters"),
    )


def compound_self_counter_keyword_action_template(
    text: str,
    *,
    resolved_x: int | None = None,
) -> tuple[str, tuple[Mapping[str, Any], ...], None, tuple[str, ...]] | None:
    """Lower '<Adapt|Monstrosity> <N|0|X>, then draw <a|N> card(s).' into a sequence."""

    match = _COMPOUND_DRAW_ACTION.fullmatch(text.strip())
    if match is None:
        return None
    action = SelfCounterKeywordAction(match.group("action").casefold())
    amount = _parse_self_counter_amount(match.group("amount"), resolved_x=resolved_x)
    if amount is None:
        return None
    raw_draw = match.group("draw")
    draw_amount = 1 if raw_draw.casefold() in {"a", "an"} else fixed_number(raw_draw)
    if draw_amount <= 0:
        return None
    return (
        f"keyword-action-{action.value}-compound-draw-v1",
        (
            {
                "op": "fixed_self_counter_keyword_action",
                "action": action.value,
                "amount": amount,
                "source": "$source",
            },
            {
                "op": "draw",
                "player": "$controller",
                "amount": draw_amount,
            },
        ),
        None,
        (action.value, "cr-122-counters", "draw"),
    )


def controlled_counter_monstrosity_activation(ability, text, *, public_timing):
    """Lower the exact live counter-total definition on a nonmana activation."""
    if (not re.fullmatch(r"Monstrosity X, where X is the number of counters among creatures you control\.?",
                         text.strip(), re.I)
            or ability.mana_ability or ability.zones != ("battlefield",)):
        return None
    from ..rules.controlled_counter_monstrosity import (
        CONTROLLED_COUNTER_MONSTROSITY_MECHANIC,
        controlled_counter_monstrosity_cost_is_closed, controlled_counter_monstrosity_effect,
    )
    from .activated_costs import activated_ability_cost

    if not controlled_counter_monstrosity_cost_is_closed(activated_ability_cost(ability, public_timing=public_timing)):
        return None
    return ("keyword-action-monstrosity-controlled-creature-counters-v1",
            (controlled_counter_monstrosity_effect(),), None,
            ("monstrosity", "cr-122-counters", CONTROLLED_COUNTER_MONSTROSITY_MECHANIC))


__all__ = [
    "FixedSelfCounterKeywordActionTemplate",
    "SelfCounterKeywordAction",
    "compound_self_counter_keyword_action_template",
    "fixed_self_counter_keyword_action_template",
    "variable_self_counter_keyword_action_template",
    "zero_adapt_effect_template",
    "zero_monstrosity_effect_template",
]
