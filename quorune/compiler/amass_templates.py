from __future__ import annotations

"""Closed Oracle lowering for one fixed positive Amass instruction."""

from dataclasses import dataclass
from ..native_rules import native
from typing import Any, Mapping

from ..amass import FixedAmassSpec, canonical_amass_subtype
from .fixed_numbers import fixed_number


@dataclass(frozen=True, slots=True)
class FixedAmassTemplate:
    spec: FixedAmassSpec

    @property
    def template_id(self) -> str:
        subtype = self.spec.subtype.casefold().replace(" ", "-")
        return f"amass-{subtype}-fixed-{self.spec.amount}-v1"

    @property
    def effects(self) -> tuple[Mapping[str, Any], ...]:
        return (
            {
                "op": "amass",
                "subtype": self.spec.subtype,
                "amount": self.spec.amount,
            },
        )

    @property
    def mechanics(self) -> tuple[str, ...]:
        return ("amass", "cr-111-tokens", "cr-122-counters")

    def compiled(
        self,
    ) -> tuple[
        str,
        tuple[Mapping[str, Any], ...],
        None,
        tuple[str, ...],
    ]:
        return self.template_id, self.effects, None, self.mechanics


def fixed_amass_effect_template(text: str) -> FixedAmassTemplate | None:
    """Parse exactly one unmodified fixed positive Amass action."""

    parsed = native.parse_fixed_amass(" ".join(text.split()), str.isdecimal)
    if parsed is None:
        return None
    subtype, count = parsed
    subtype = canonical_amass_subtype(subtype)
    amount = fixed_number(count)
    if subtype is None or amount <= 0:
        return None
    return FixedAmassTemplate(FixedAmassSpec(subtype=subtype, amount=amount))


def cast_amass_effect_template(binding, body):
    from ..cast_event_amounts import CAST_MANA_VALUE_MECHANIC
    from ..rules.amass_capability_shapes import cast_amass_condition, cast_amass_effect
    from ..scalar_effect_amount_model import SCALAR_AMOUNT_MECHANIC
    from ..replacement.immutable import FrozenMap

    if ((binding.event.value, binding.active_zone) != ("spell.cast", "battlefield")
            or FrozenMap(binding.event_condition or {}) != FrozenMap(cast_amass_condition())):
        return None
    subject = native.parse_cast_amass(" ".join(body.casefold().replace("’", "'").split()))
    subtype = canonical_amass_subtype(subject) if subject is not None else None
    if subtype is None:
        return None
    return ("controller-noncreature-cast-amass-mana-value-v1", (cast_amass_effect(subtype.title()),), None,
            ("amass", "cr-111-tokens", "cr-122-counters", SCALAR_AMOUNT_MECHANIC, CAST_MANA_VALUE_MECHANIC))


__all__ = ["FixedAmassTemplate", "fixed_amass_effect_template"]
