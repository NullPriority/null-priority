"""Neutral compiler template for alternative-cost-paid self-entry draw triggers.

Matches closed wordings of the form:
    When this <permanent-type>|<card_name> enters, if its <alt-cost> cost was paid, [you ]draw N card(s).

Generalizes over ``prowl``, ``spectacle``, and ``freerunning`` (``surge``
remains owned by ``paid_alternative_cast_results``) with fixed positive
integer draw counts and strict singular/plural noun agreement.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from typing import Any

from ..rules.capabilities import CapabilityRegistry
from ..rules.prowl_paid_etb import (
    ACTIVE_ZONE,
    DEPENDENCIES,
    EVENT,
    MECHANIC,
    SUPPORTED_ALT_COST_METHODS,
    TEMPLATE,
    alt_cost_entry_condition,
    alt_cost_paid_draw_effect,
)
from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type
from . import regex_working_set as re
from .dependency_gate import dependency_gate
from .effect_template_result import CompiledEffectTemplate
from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number
from .ir_model import OracleNode, OracleResidual, SourceSpan


_METHODS_PATTERN = "|".join(sorted(SUPPORTED_ALT_COST_METHODS))
_TRIGGER_PATTERN = re.compile(
    rf"When (?P<source>.+?) enters, if its (?P<method>{_METHODS_PATTERN}) cost was paid, "
    rf"(?:you )?draw (?P<count>{FIXED_COUNT_PATTERN}) (?P<noun>cards?)\.",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class AltCostPaidEtbDrawSpec:
    """Parsed closed specification for one alt-cost-paid self-entry draw trigger."""

    method: str
    count: int
    source_text: str


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def parse_alt_cost_paid_etb_draw(
    text: str,
    *,
    card_name: str | None = None,
    allowed_methods: Collection[str] = SUPPORTED_ALT_COST_METHODS,
) -> AltCostPaidEtbDrawSpec | None:
    """Parse one closed alt-cost-paid self-entry draw sentence, or return None.

    Fails closed on:
    - unsupported alternative-cost keywords (e.g., madness, kicker, blitz, additional)
    - negated/reordered clauses or trailing riders (instead, otherwise, then, and)
    - optional/targeted/opponent/variable draws
    - singular/plural mismatch ('draw a cards.', 'draw two card.')
    - non-self subjects or mismatched card names
    """
    if type(text) is not str:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _TRIGGER_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    method = match.group("method").casefold()
    allowed = frozenset(m.casefold() for m in allowed_methods)
    if method not in SUPPORTED_ALT_COST_METHODS or method not in allowed:
        return None
    source_text = match.group("source").strip()
    is_self = source_self_permanent_type(source_text) is not None
    if not is_self:
        if card_name is None or not card_name.strip():
            return None
        if not SourceReferenceSpec(card_name).matches(source_text):
            return None
    count = fixed_number(match.group("count"))
    if type(count) is not int or not 1 <= count <= 99:
        return None
    noun = match.group("noun").casefold()
    if (count == 1 and noun != "card") or (count > 1 and noun != "cards"):
        return None
    return AltCostPaidEtbDrawSpec(method=method, count=count, source_text=source_text)


def alt_cost_paid_etb_draw_template(
    text: str,
    *,
    card_name: str | None = None,
    allowed_methods: Collection[str] = SUPPORTED_ALT_COST_METHODS,
) -> CompiledEffectTemplate | None:
    """Compile the closed effect tuple for an alt-cost-paid self-entry draw line."""
    spec = parse_alt_cost_paid_etb_draw(
        text,
        card_name=card_name,
        allowed_methods=allowed_methods,
    )
    if spec is None:
        return None
    return (
        TEMPLATE,
        (alt_cost_paid_draw_effect(spec.count),),
        None,
        (
            "cr-603-handling-triggered-abilities",
            "cr-121-drawing-a-card",
            "fixed-typed-event-effect-trigger",
            MECHANIC,
        ),
    )


def prowl_paid_etb_trigger_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: SourceSpan,
    card_name: str,
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
    trusted_mechanics: frozenset[str] = frozenset(),
    allowed_methods: Collection[str] = SUPPORTED_ALT_COST_METHODS,
    **_unused: Any,
) -> OracleNode | None:
    """Lower one closed alt-cost-paid self-entry draw trigger to an ``OracleNode``."""
    spec = parse_alt_cost_paid_etb_draw(
        material_line,
        card_name=card_name,
        allowed_methods=allowed_methods,
    )
    if spec is None:
        return None
    effects = (alt_cost_paid_draw_effect(spec.count),)
    mechanics = (
        "cr-603-handling-triggered-abilities",
        "cr-121-drawing-a-card",
        "fixed-typed-event-effect-trigger",
        MECHANIC,
    )
    gate = dependency_gate(
        mechanics=mechanics,
        effects=effects,
        target_schema=None,
        trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        explicit_capabilities=DEPENDENCIES,
    )
    residual_ids = gate.blocked_residuals(
        residuals,
        text=line,
        span=span,
        reason="Alternative-cost-paid entry draw requires sealed cast-payment provenance",
    )
    return OracleNode(
        node_id=node_id,
        kind="triggered_ability",
        text=line,
        span=span,
        active_zone=ACTIVE_ZONE,
        event=EVENT,
        event_condition=alt_cost_entry_condition(spec.method),
        lowerable=True,
        exact=not residual_ids,
        template_id=TEMPLATE,
        effects=effects,
        target_schema=None,
        mechanics=mechanics,
        residual_ids=residual_ids,
        **gate.node_capabilities(),
    )


__all__ = [
    "AltCostPaidEtbDrawSpec",
    "alt_cost_paid_etb_draw_template",
    "parse_alt_cost_paid_etb_draw",
    "prowl_paid_etb_trigger_node",
]
