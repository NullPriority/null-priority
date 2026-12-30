"""Neutral owner for static hand-zone historic cycling grants.

CR 402.1, 602.1, 602.2, 611.3a, 611.3b, 613.1f, 700.6, 702.29, 702.29a, 702.29b:
"Each historic card in your hand has cycling <cost>."

Strictly grants a fixed ordinary-mana cycling activated ability to historic
cards (CR 700.6: artifact card type, legendary supertype, or Saga subtype) in
the source permanent's controller's hand while the source remains unphased on
the battlefield with a current trusted static component. Reuses the existing
trusted hand-zone cycling grant capability and granted-cycling activation
helpers so no new capability or commit-path change is required.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from typing import Any

from ..abilities import ActivatedAbility
from ..replacement.immutable import thaw_value
from .hand_zone_cycling_grant import (
    CAPABILITY_ID,
    DEPENDENCIES,
    EVENT,
    FULL_DEPENDENCIES,
    GRANTED_CYCLING_ABILITY_PREFIX,
    GRANTED_CYCLING_LINE_INDEX_BASE,
    granted_cycling_activated_ability,
    normalize_cycling_mana_cost,
)


HANDLER_ID = "continuous.ability.hand-historic-cycling-grant.v1"
SCHEMA_VERSION = 1
TEMPLATE_ID = "fixed-hand-historic-cycling-grant-v1"
SELECTOR_HISTORIC = "historic"
HISTORIC_LINE_INDEX_OFFSET = 100

RULE_REFERENCES: tuple[str, ...] = (
    "402.1",
    "602.1",
    "602.2",
    "611.3a",
    "611.3b",
    "613.1f",
    "700.6",
    "702.29",
    "702.29a",
    "702.29b",
)

MECHANICS: tuple[str, ...] = (
    "cycling",
    "cr-402-1-hand",
    "cr-613-1f-layer6-abilities",
    "cr-700-6-historic",
    "cr-702-29a-cycling",
)

_DESCRIPTOR_KEYS: frozenset[str] = frozenset(
    {
        "handler_id",
        "schema_version",
        "event",
        "selector",
        "cost_text",
    }
)


def is_historic_type_parts(
    types: Any,
    subtypes: Any,
    supertypes: Any,
) -> bool:
    """CR 700.6: artifact type, legendary supertype, or Saga subtype."""
    types_cf = {str(item).casefold() for item in (types or ())}
    subtypes_cf = {str(item).casefold() for item in (subtypes or ())}
    supertypes_cf = {str(item).casefold() for item in (supertypes or ())}
    return (
        "artifact" in types_cf
        or "legendary" in supertypes_cf
        or "saga" in subtypes_cf
    )


def is_historic_type_line(type_line: str) -> bool:
    """Return True when ``type_line`` designates a historic card (CR 700.6)."""
    if type(type_line) is not str:
        raise ValueError("type_line must be a string")
    if "\u2014" in type_line:
        left, right = type_line.split("\u2014", 1)
    elif "-" in type_line:
        left, right = type_line.split("-", 1)
    else:
        left, right = type_line, ""
    left_tokens = {tok.strip().casefold() for tok in left.split() if tok.strip()}
    right_tokens = {tok.strip().casefold() for tok in right.split() if tok.strip()}
    return (
        "artifact" in left_tokens
        or "legendary" in left_tokens
        or "saga" in right_tokens
    )


def build_hand_historic_cycling_descriptor(*, cost_text: str) -> dict[str, Any]:
    """Build a canonical closed descriptor for one hand-zone historic cycling grant."""
    canonical_cost, _ = normalize_cycling_mana_cost(cost_text)
    return {
        "handler_id": HANDLER_ID,
        "schema_version": SCHEMA_VERSION,
        "event": EVENT,
        "selector": SELECTOR_HISTORIC,
        "cost_text": canonical_cost,
    }


def validate_hand_historic_cycling_descriptor(
    descriptor: Mapping[str, Any],
) -> str:
    """Validate one closed historic hand-zone cycling grant descriptor."""
    if not isinstance(descriptor, Mapping):
        raise ValueError("Historic hand-zone cycling grant descriptor must be a mapping")
    raw = thaw_value(descriptor)
    if not isinstance(raw, Mapping) or set(raw) != _DESCRIPTOR_KEYS:
        raise ValueError("Historic hand-zone cycling grant descriptor has invalid keys")
    if raw["handler_id"] != HANDLER_ID:
        raise ValueError("Historic hand-zone cycling grant descriptor has invalid handler_id")
    if type(raw["schema_version"]) is not int or raw["schema_version"] != SCHEMA_VERSION:
        raise ValueError("Historic hand-zone cycling grant descriptor has invalid schema_version")
    if raw["event"] != EVENT:
        raise ValueError("Historic hand-zone cycling grant descriptor has invalid event")
    if raw["selector"] != SELECTOR_HISTORIC:
        raise ValueError("Historic hand-zone cycling grant descriptor has invalid selector")
    canonical_cost, _ = normalize_cycling_mana_cost(raw["cost_text"])
    return canonical_cost


@dataclass(frozen=True, slots=True)
class HandHistoricCyclingGrantHandler:
    """Runtime continuous-layer component for controller-hand historic cycling grants."""

    handler_id: str = HANDLER_ID
    schema_version: int = SCHEMA_VERSION
    family: str = CAPABILITY_ID
    event: str = EVENT
    rule_references: tuple[str, ...] = RULE_REFERENCES
    capability_dependencies: tuple[str, ...] = FULL_DEPENDENCIES

    def validate(self, descriptor: Mapping[str, Any]) -> str:
        return validate_hand_historic_cycling_descriptor(descriptor)

    def may_affect_static_components(self, descriptor: Mapping[str, Any]) -> bool:
        self.validate(descriptor)
        return False

    def lower(self, descriptor: Mapping[str, Any], context: Any) -> tuple[Any, ...]:
        del context
        self.validate(descriptor)
        return ()


def matches_hand_historic_cycling_recipient(
    host: Any,
    card: Any,
    data: Mapping[str, Any],
) -> bool:
    """Return True iff ``card`` in hand is currently a historic card (CR 700.6)."""
    if (
        getattr(card, "zone", None) != "hand"
        or getattr(card, "object_kind", None) != "card"
        or getattr(card, "is_token", False)
        or getattr(card, "face_down", False)
    ):
        return False
    types, subtypes, supertypes = host._type_parts(str(data.get("type_line") or ""))
    return is_historic_type_parts(types, subtypes, supertypes)


def _semantics_has_handler(semantics: Any) -> bool:
    from . import cross_zone_characteristics

    present = cross_zone_characteristics._characteristic_eval_handler_ids(semantics)
    if present is not None:
        return HANDLER_ID in present
    for program in semantics.programs_for_event(EVENT):
        for descriptor in getattr(program, "handlers", ()):
            if isinstance(descriptor, Mapping) and descriptor.get("handler_id") == HANDLER_ID:
                return True
    return False


def granted_hand_historic_cycling_abilities(
    host: Any,
    card: Any,
) -> tuple[ActivatedAbility, ...]:
    """Return cycling abilities currently granted to historic ``card`` in its owner's hand."""
    if (
        getattr(card, "zone", None) != "hand"
        or getattr(card, "object_kind", None) != "card"
        or getattr(card, "is_token", False)
        or getattr(card, "face_down", False)
    ):
        return ()
    semantics = getattr(host, "semantics", None)
    if semantics is None or not _semantics_has_handler(semantics):
        return ()

    card_data: Mapping[str, Any] | None = None
    found: dict[str, ActivatedAbility] = {}
    for source in host._semantic_event_sources(zones={"battlefield"}):
        if source.controller != card.owner or getattr(source, "phased_out", False):
            continue
        for key in host._effective_static_component_keys(source):
            program = semantics.get(key)
            if (
                program is None
                or program.event != EVENT
                or not host.semantic_program_is_current_trusted(program)
            ):
                continue
            for descriptor in getattr(program, "handlers", ()):
                if not isinstance(descriptor, Mapping) or descriptor.get("handler_id") != HANDLER_ID:
                    continue
                try:
                    cost_text = validate_hand_historic_cycling_descriptor(descriptor)
                except (TypeError, ValueError):
                    continue
                if card_data is None:
                    card_data = host._effective_card_data(card)
                if not matches_hand_historic_cycling_recipient(host, card, card_data):
                    continue
                identity = f"{source.logical_object_id}:{key}:{SELECTOR_HISTORIC}:{cost_text}"
                suffix = sha256(identity.encode("utf-8")).hexdigest()[:20]
                ability_id = f"{GRANTED_CYCLING_ABILITY_PREFIX}{suffix}"
                if ability_id in found:
                    continue
                line_index = GRANTED_CYCLING_LINE_INDEX_BASE + HISTORIC_LINE_INDEX_OFFSET + len(found)
                found[ability_id] = granted_cycling_activated_ability(
                    ability_id=ability_id,
                    line_index=line_index,
                    cost_text=cost_text,
                )
    return tuple(found[key] for key in sorted(found))


def hand_historic_cycling_grant_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required trusted capabilities for a matching static program."""
    handlers = tuple(getattr(program, "handlers", ()) or ())
    mentions_handler = any(
        isinstance(descriptor, Mapping) and descriptor.get("handler_id") == HANDLER_ID
        for descriptor in handlers
    )
    if not mentions_handler:
        return ()
    if (
        getattr(program, "event", None) != EVENT
        or getattr(program, "active_zone", None) != "battlefield"
        or getattr(program, "target_schema", None) is not None
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "effects", ())
        or len(handlers) != 1
    ):
        raise ValueError(
            "Historic hand-zone cycling grant requires one battlefield characteristics.evaluate handler"
        )
    validate_hand_historic_cycling_descriptor(handlers[0])
    return FULL_DEPENDENCIES


__all__ = [
    "CAPABILITY_ID",
    "DEPENDENCIES",
    "EVENT",
    "FULL_DEPENDENCIES",
    "HANDLER_ID",
    "HISTORIC_LINE_INDEX_OFFSET",
    "HandHistoricCyclingGrantHandler",
    "MECHANICS",
    "RULE_REFERENCES",
    "SCHEMA_VERSION",
    "SELECTOR_HISTORIC",
    "TEMPLATE_ID",
    "build_hand_historic_cycling_descriptor",
    "granted_hand_historic_cycling_abilities",
    "hand_historic_cycling_grant_runtime_dependencies",
    "is_historic_type_line",
    "is_historic_type_parts",
    "matches_hand_historic_cycling_recipient",
    "validate_hand_historic_cycling_descriptor",
]
