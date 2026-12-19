from __future__ import annotations

"""Cast-option integration for fixed public alternative costs."""

import copy
from collections.abc import Mapping
from typing import Any, Protocol

from ...compiled_public_alternative_costs import (
    compiled_fixed_public_alternative_cost_specs,
)
from ...public_alternative_costs import (
    fixed_public_alternative_condition_met,
)


class FixedPublicAlternativeCostHost(Protocol):
    state: Any
    semantics: Any

    def card_record(self, card: Any) -> Any: ...

    def _effective_static_component_keys(
        self, card: Any
    ) -> tuple[str, ...]: ...

    def semantic_program_is_current_trusted(self, program: Any) -> bool: ...

    def _alternate_cost_condition_met(
        self, seat: str, condition: Mapping[str, Any]
    ) -> bool: ...


def alternative_cost_condition_met(
    host: FixedPublicAlternativeCostHost,
    seat: str,
    card: Any,
    condition: Mapping[str, Any],
) -> bool:
    """Dispatch typed public conditions without changing legacy ownership."""

    if "kind" in condition:
        from .source_placement import casting_affordability_host, cast_payment_read_host

        projected = cast_payment_read_host(casting_affordability_host(host, card), seat)
        if projected is not host:
            host = projected
            card = host.state.cards[card.object_id]
        return fixed_public_alternative_condition_met(
            host, seat, card, condition
        )
    return host._alternate_cost_condition_met(seat, condition)


def _compatible_payment(price, mandatory):
    """CR 113.2b. The same closed combination is legal at quote and commit."""
    if not isinstance(mandatory, (list, tuple)):
        return False
    if not mandatory:
        return True
    if len(mandatory) != 1 or price.additional_costs:
        return False
    from ..casting_additional_cost_groups import fixed_life_payment_additional_cost
    from ..casting_additional_costs import AdditionalCostError, fixed_single_sacrifice_price

    try:
        return (
            fixed_life_payment_additional_cost(mandatory[0]) is not None
            or fixed_single_sacrifice_price({"additional_costs": mandatory}) is not None
        )
    except AdditionalCostError:
        return False


def with_fixed_public_alternative_costs(
    host: FixedPublicAlternativeCostHost,
    card: Any,
    schema: Mapping[str, Any],
    *,
    suppress_source_costs: bool,
) -> dict[str, Any] | None:
    """Add one current complete-card-admitted alternative cost."""

    result = copy.deepcopy(dict(schema))
    specs = (
        compiled_fixed_public_alternative_cost_specs(host, card)
        if not suppress_source_costs
        else ()
    )
    if not specs:
        return result
    if len(specs) != 1 or result.get("alternate_costs") or result.get("optional_costs"):
        return None
    if not _compatible_payment(specs[0], result.get("additional_costs", ())):
        return None
    result["alternate_costs"] = [specs[0].cast_cost_option()]
    return result


def _validate_public_payments(price, option, schema):
    """Validate the committed nonmana obligations before any payment is made."""
    from ...additional_cost_vocabulary import ZONE_CHANGE_COST_KIND
    from ..casting_additional_costs import fixed_zone_change_additional_cost

    # The public-price decorator only composes a single mandatory sacrifice or fixed life payment.
    # Other owners can append costs, e.g. a granted Retrace land discard.
    mandatory = (schema or {}).get("additional_costs", ())
    if not _compatible_payment(price, mandatory):
        raise ValueError("Incompatible additional casting costs")
    required = [*mandatory, *price.to_dict()["additional_costs"]]
    paid = option.get("additional_costs", ())
    if list(paid[:len(required)]) != required:
        raise ValueError("The alternative price lost an additional cost")
    selections = option.get("selected_additional_costs", ())
    for position, descriptor in enumerate(required):
        cost = fixed_zone_change_additional_cost(descriptor)
        if cost is None:
            continue
        matches = [
            selection for selection in selections
            if isinstance(selection, Mapping) and selection.get("kind") == ZONE_CHANGE_COST_KIND
            and type(selection.get("cost_position")) is int
            and selection.get("cost_position") == position
        ]
        if len(matches) != 1 or matches[0].get("operation") != cost.operation:
            raise ValueError("The alternative requires exactly one selection for each zone cost")


def validate_public_alternative(host, seat, card, option, *, committed_schema=None, committing=False):
    """Check the current face, source and condition before paying a quoted price."""
    raw = option.get("fixed_public_alternative_cost")
    if raw is None:
        if committing:
            raise ValueError("Missing public alternative contract")
        return
    from ...public_alternative_costs import FixedPublicAlternativeCostSpec

    price = FixedPublicAlternativeCostSpec.from_dict(raw)
    if compiled_fixed_public_alternative_cost_specs(host, card) != (price,):
        raise ValueError("The alternative casting ability changed")
    if not alternative_cost_condition_met(host, seat, card, price.condition.to_dict()):
        raise ValueError("The alternative casting condition no longer holds")
    if committing:
        _validate_public_payments(price, option, committed_schema)


__all__ = [
    "alternative_cost_condition_met",
    "FixedPublicAlternativeCostHost",
    "with_fixed_public_alternative_costs",
]
