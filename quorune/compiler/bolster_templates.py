from __future__ import annotations

"""Closed Oracle lowering for ordinary Bolster instructions."""

from dataclasses import dataclass
from . import regex_working_set as re
from typing import Any, Mapping

from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number

DIFFERENTLY_NAMED_ARTIFACT_TOKENS_AMOUNT = "differently_named_artifact_tokens"
_BOLSTER_X_REMINDER = (
    "choose a creature with the least toughness among creatures you control "
    "and put x +1/+1 counters on it."
)


@dataclass(frozen=True, slots=True)
class FixedBolsterTemplate:
    """One fixed positive Bolster N or dynamic Bolster X keyword action."""

    amount: int | str

    def __post_init__(self) -> None:
        if self.amount == DIFFERENTLY_NAMED_ARTIFACT_TOKENS_AMOUNT:
            return
        if type(self.amount) is not int or self.amount <= 0:
            raise ValueError("Bolster amount must be a positive exact integer")

    @property
    def template_id(self) -> str:
        if self.amount == DIFFERENTLY_NAMED_ARTIFACT_TOKENS_AMOUNT:
            return "bolster-differently-named-artifact-tokens-v1"
        return f"bolster-fixed-{self.amount}-v1"

    @property
    def effects(self) -> tuple[Mapping[str, Any], ...]:
        return (
            {
                "op": "fixed_bolster",
                "player": "$controller",
                "amount": self.amount,
            },
        )

    @property
    def mechanics(self) -> tuple[str, ...]:
        return ("bolster", "cr-122-counters")

    def compiled(
        self,
    ) -> tuple[
        str,
        tuple[Mapping[str, Any], ...],
        None,
        tuple[str, ...],
    ]:
        return self.template_id, self.effects, None, self.mechanics


def fixed_bolster_effect_template(text: str) -> FixedBolsterTemplate | None:
    """Parse one closed fixed Bolster N or distinct-artifact-token Bolster X action."""

    normalized = " ".join(text.strip().split())
    match = re.fullmatch(
        rf"bolster (?P<amount>{FIXED_COUNT_PATTERN})\.?",
        normalized,
        re.IGNORECASE,
    )
    if match is not None:
        amount = fixed_number(match.group("amount"))
        return FixedBolsterTemplate(amount) if amount > 0 else None

    dynamic_match = re.fullmatch(
        r"bolster x, where x is the number of differently named artifact tokens you control\.?"
        r"(?: \((?P<reminder>[^()]+)\))?",
        normalized,
        re.IGNORECASE,
    )
    if dynamic_match is not None:
        reminder = dynamic_match.group("reminder")
        if reminder is not None and reminder.casefold() != _BOLSTER_X_REMINDER:
            return None
        return FixedBolsterTemplate(DIFFERENTLY_NAMED_ARTIFACT_TOKENS_AMOUNT)
    return None


__all__ = [
    "DIFFERENTLY_NAMED_ARTIFACT_TOKENS_AMOUNT",
    "FixedBolsterTemplate",
    "fixed_bolster_effect_template",
]
