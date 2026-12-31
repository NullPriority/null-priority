"""Closed upward half-current-life activation price (CR 107.1b, 119.4)."""

from __future__ import annotations

from collections.abc import Mapping

from ...activated_ability_descriptor import FRACTIONAL_LIFE_PAYMENT_FIELD
from ...fractional_life_payment_model import (
    FRACTIONAL_LIFE_PAYMENT_CAPABILITY,
    FractionalLifePaymentSpec,
)
from ...life_state import _current_life, LifeStateError
from ...replacement.immutable import thaw_value


ACTIVATION_FRACTIONAL_LIFE_FIELD = FRACTIONAL_LIFE_PAYMENT_FIELD
ACTIVATION_FRACTIONAL_LIFE_PROPOSAL_FIELD = "fractional_life_payment_amount"


def fractional_life_amount(host, seat, ability) -> int:
    """Compute the current CR 119.4 upward-half life cost for the payer."""
    spec = getattr(ability, "fractional_life_payment", None)
    if spec is None:
        return ability.life_payment
    if not isinstance(spec, FractionalLifePaymentSpec):
        raise LifeStateError("Fractional life payment requires a typed upward-half spec")
    return spec.amount(_current_life(host, seat))


def fractional_life_details(host, seat, ability) -> dict[str, int]:
    """Snapshot the quoted half-life price into proposal details."""
    if getattr(ability, "fractional_life_payment", None) is None:
        return {}
    from .model import ActivationProposalError

    try:
        amount = fractional_life_amount(host, seat, ability)
    except LifeStateError as exc:
        raise ActivationProposalError(
            "Fractional life price is unavailable",
            reason="fractional_life_unavailable",
        ) from exc
    return {ACTIVATION_FRACTIONAL_LIFE_PROPOSAL_FIELD: amount}


def activation_life_payment_from_proposal(ability, details) -> int:
    """Read the validated life payment amount from a committed proposal."""
    if getattr(ability, "fractional_life_payment", None) is not None:
        from ..action_proposals import thaw_json
        from .model import ActivationProposalError

        raw = thaw_json(details)
        if (not isinstance(raw, Mapping)
                or ACTIVATION_FRACTIONAL_LIFE_PROPOSAL_FIELD not in raw):
            raise ActivationProposalError(
                "Missing quoted fractional life payment",
                reason="stale_fractional_life_price",
            )
        amount = raw[ACTIVATION_FRACTIONAL_LIFE_PROPOSAL_FIELD]
        if type(amount) is not int or amount < 0:
            raise ActivationProposalError(
                "Quoted fractional life payment must be a nonnegative integer",
                reason="stale_fractional_life_price",
            )
        return amount
    from .commander_identity_life import activation_life_from_proposal

    return activation_life_from_proposal(ability, details)


def activation_fractional_life_runtime_dependencies(program) -> tuple[str, ...]:
    """Validate and declare runtime capability for activated half-life costs."""
    from ...compiler.activated_costs import activated_ability_cost
    from ...semantic_runtime.activated_abilities import (
        ACTIVATED_ABILITY_CATALOG_HANDLER_ID,
        ActivatedAbilityCatalogHandler,
    )

    schema = getattr(program, "cost_schema", None)
    handlers = tuple(getattr(program, "handlers", ()) or ())
    catalogs = [
        handler for handler in handlers
        if isinstance(handler, Mapping) and handler.get("handler_id") == ACTIVATED_ABILITY_CATALOG_HANDLER_ID
    ]
    has_in_schema = isinstance(schema, Mapping) and FRACTIONAL_LIFE_PAYMENT_FIELD in schema
    has_in_catalog = any(
        isinstance(raw := row.get("ability"), Mapping) and FRACTIONAL_LIFE_PAYMENT_FIELD in raw
        for row in catalogs
    )
    has_in_deps = bool(catalogs) and FRACTIONAL_LIFE_PAYMENT_CAPABILITY in (
        getattr(program, "capability_dependencies", ()) or ()
    )
    if not (has_in_schema or has_in_catalog or has_in_deps):
        return ()
    if (
        (program.event, program.active_zone) != ("activate", "battlefield")
        or len(handlers) != 1
        or len(catalogs) != 1
        or not isinstance(schema, Mapping)
    ):
        raise ValueError(
            "Fractional life activation cost requires one battlefield activated-ability catalog"
        )
    ability = ActivatedAbilityCatalogHandler().validate(catalogs[0])
    expected_spec = FractionalLifePaymentSpec()
    if (
        ability.fractional_life_payment != expected_spec
        or not ability.compiled_cost
        or ability.mana_ability
        or ability.zones != ("battlefield",)
        or ability.life_payment
    ):
        raise ValueError(
            "Fractional life activation cost requires an ordinary compiled battlefield ability"
        )
    if thaw_value(schema) != activated_ability_cost(ability):
        raise ValueError(
            "Fractional life activation cost schema must match its cataloged ability"
        )
    return (FRACTIONAL_LIFE_PAYMENT_CAPABILITY,)


def validate_fractional_life_ability(ability) -> None:
    """Enforce ordinary battlefield non-mana isolation for half-life activation costs."""
    spec = ability.fractional_life_payment
    if spec is None:
        return
    if (
        not isinstance(spec, FractionalLifePaymentSpec)
        or ability.zones != ("battlefield",)
        or ability.mana_ability
        or ability.life_payment != 0
        or ability.mana_cost_options
        or ability.complex_symbols
        or ability.loyalty_delta is not None
        or ability.loyalty_x
        or ability.choices
        or ability.discard_source
        or ability.sacrifice_source
        or ability.exile_source
        or ability.source_counter_removal_cost is not None
        or ability.source_counter_placement_cost is not None
        or ability.source_library_bottom
        or ability.source_hand_return
        or ability.exile_library_top
        or ability.exert_source
        or ability.discard_hand
        or ability.mill_library_cost
        or ability.granting_attachment_payment is not None
        or ability.variable_colored_reveal_price is not None
    ):
        raise ValueError("Fractional life payment requires an ordinary battlefield activation cost")


def merge_fractional_life_clauses(clauses: list[str]) -> list[str]:
    """Rejoin comma-split `Pay half your life, rounded up` clauses before parsing."""
    from ...compiler.fractional_life_payment_templates import fractional_life_payment_from_text

    merged: list[str] = []
    index = 0
    while index < len(clauses):
        if index + 1 < len(clauses):
            pair = f"{clauses[index]}, {clauses[index + 1]}"
            if fractional_life_payment_from_text(pair) is not None:
                merged.append(pair)
                index += 2
                continue
        merged.append(clauses[index])
        index += 1
    return merged


def parse_fractional_life_clause(clause: str, *, existing_spec, life_payment: int):
    """Parse one fractional-life cost clause, rejecting duplicates or fixed life mixes."""
    from ...compiler.fractional_life_payment_templates import fractional_life_payment_from_text

    spec = fractional_life_payment_from_text(clause)
    if spec is None:
        return False, existing_spec, False
    if existing_spec is not None or life_payment:
        return True, existing_spec, True
    return True, spec, False
