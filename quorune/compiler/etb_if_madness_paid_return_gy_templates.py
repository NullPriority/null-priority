"""Neutral compiler template for madness-paid self-entry graveyard return triggers.

Matches closed wordings of the form:
    When this <permanent-type>|<card_name> enters[ the battlefield], if its madness cost was paid,
    [you may ]return target <card-filter> from <graveyard-scope> to <hand-owner>.

Reuses ``PublicGraveyardCardTargetSpec`` and ``source_self_permanent_type`` /
``SourceReferenceSpec`` without card-name or Oracle-ID dispatch.
"""

from __future__ import annotations

from typing import Any

from ..rules.capabilities import CapabilityRegistry
from ..rules.etb_if_madness_paid_return_gy import (
    ACTIVE_ZONE,
    DEPENDENCIES,
    EVENT,
    EtbIfMadnessPaidReturnGySpec,
    MECHANIC,
    TEMPLATE,
    etb_if_madness_paid_return_gy_effect,
    etb_if_madness_paid_return_gy_target_schema,
    madness_entry_condition,
)
from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type
from . import regex_working_set as re
from .dependency_gate import dependency_gate
from .effect_template_result import CompiledEffectTemplate
from .ir_model import OracleNode, OracleResidual, SourceSpan


_CARD_FILTER_MAP: dict[str, str] = {
    "card": "card",
    "creature card": "creature",
    "artifact or enchantment card": "artifact_or_enchantment",
    "creature or land card": "creature_or_land",
}

_BODY_PATTERN = re.compile(
    r"if its madness cost was paid, "
    r"(?P<may>you may )?return target "
    r"(?P<target>creature card|artifact or enchantment card|creature or land card|card) "
    r"from (?P<scope>a graveyard|any graveyard|your graveyard|an opponent['’]s graveyard) "
    r"to (?P<dest>its owner['’]s hand|your hand|their hand)\.",
    re.IGNORECASE,
)

_TRIGGER_PATTERN = re.compile(
    r"When (?P<source>.+?) enters(?: the battlefield)?, (?P<body>.+)",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _parse_body(body: str) -> EtbIfMadnessPaidReturnGySpec | None:
    match = _BODY_PATTERN.fullmatch(_normalize(body))
    if match is None:
        return None
    card_filter = _CARD_FILTER_MAP.get(match.group("target").casefold())
    if card_filter is None:
        return None
    scope = match.group("scope").casefold()
    dest = match.group("dest").casefold()
    if scope in {"a graveyard", "any graveyard"}:
        if dest != "its owner's hand":
            return None
        owner_relation = "any"
    elif scope == "your graveyard":
        if dest not in {"your hand", "its owner's hand"}:
            return None
        owner_relation = "own"
    elif scope == "an opponent's graveyard":
        if dest not in {"its owner's hand", "their hand"}:
            return None
        owner_relation = "opponent"
    else:
        return None
    optional = match.group("may") is not None
    return EtbIfMadnessPaidReturnGySpec(
        card_filter=card_filter,
        owner_relation=owner_relation,
        optional=optional,
    )


def parse_etb_if_madness_paid_return_gy(
    text: str,
    *,
    card_name: str | None = None,
    source_is_permanent: bool | None = True,
) -> EtbIfMadnessPaidReturnGySpec | None:
    """Parse one closed madness-paid self-entry graveyard return sentence."""
    if source_is_permanent is not True or type(text) is not str:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    match = _TRIGGER_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    source_text = match.group("source").strip()
    is_self = source_self_permanent_type(source_text) is not None
    if not is_self:
        if card_name is None or not card_name.strip():
            return None
        if not SourceReferenceSpec(card_name).matches(source_text):
            return None
    return _parse_body(match.group("body"))


def _compiled_from_spec(spec: EtbIfMadnessPaidReturnGySpec) -> CompiledEffectTemplate:
    return (
        TEMPLATE,
        (etb_if_madness_paid_return_gy_effect(spec),),
        etb_if_madness_paid_return_gy_target_schema(spec),
        (
            "cr-603-handling-triggered-abilities",
            "cr-115-targets",
            "return-to-owner-hand",
            "madness",
            MECHANIC,
        ),
    )


def etb_if_madness_paid_return_gy_body_template(
    body: str,
    *,
    source_is_permanent: bool | None = True,
) -> CompiledEffectTemplate | None:
    """Compile the trigger body after ``When <self> enters, ``."""
    if source_is_permanent is not True or type(body) is not str:
        return None
    spec = _parse_body(body)
    return _compiled_from_spec(spec) if spec is not None else None


def etb_if_madness_paid_return_gy_template(
    text: str,
    *,
    card_name: str | None = None,
    source_is_permanent: bool | None = True,
) -> CompiledEffectTemplate | None:
    """Compile one full madness-paid self-entry graveyard return trigger line."""
    spec = parse_etb_if_madness_paid_return_gy(
        text,
        card_name=card_name,
        source_is_permanent=source_is_permanent,
    )
    return _compiled_from_spec(spec) if spec is not None else None


def etb_if_madness_paid_return_gy_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: SourceSpan,
    card_name: str | None = None,
    source_is_permanent: bool | None = True,
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
    trusted_mechanics: frozenset[str] = frozenset(),
    **_unused: Any,
) -> OracleNode | None:
    """Lower one closed madness-paid self-entry graveyard return trigger to an OracleNode."""
    compiled = etb_if_madness_paid_return_gy_template(
        material_line,
        card_name=card_name,
        source_is_permanent=source_is_permanent,
    )
    if compiled is None:
        return None
    template_id, effects, target_schema, mechanics = compiled
    gate = dependency_gate(
        mechanics=mechanics,
        effects=effects,
        target_schema=target_schema,
        trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        explicit_capabilities=DEPENDENCIES,
    )
    residual_ids = gate.blocked_residuals(
        residuals,
        text=line,
        span=span,
        reason="Madness-paid entry graveyard return lacks trusted capability closure",
    )
    return OracleNode(
        node_id=node_id,
        kind="triggered_ability",
        text=line,
        span=span,
        active_zone=ACTIVE_ZONE,
        event=EVENT,
        event_condition=madness_entry_condition(),
        lowerable=True,
        exact=not residual_ids,
        template_id=template_id,
        effects=effects,
        target_schema=target_schema,
        mechanics=mechanics,
        residual_ids=residual_ids,
        **gate.node_capabilities(),
    )


__all__ = [
    "etb_if_madness_paid_return_gy_body_template",
    "etb_if_madness_paid_return_gy_node",
    "etb_if_madness_paid_return_gy_template",
    "parse_etb_if_madness_paid_return_gy",
]
