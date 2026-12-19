from __future__ import annotations

"""Closed CR 702.185 / 613.1f hand-zone Warp keyword grants."""

from dataclasses import dataclass
from typing import Any, Mapping

from ..cast_lifecycles import (
    FIXED_CAST_LIFECYCLE_CAPABILITY_ID,
    FixedCastLifecycleKind,
    FixedCastLifecycleSpec,
    compile_fixed_cast_lifecycle,
)
from ..object_predicate import ObjectQuerySpec
from .component_registry import exact_fields
from .context import SemanticNodeError


HAND_WARP_GRANT_HANDLER = "continuous.ability.hand-warp-grant.v1"
HAND_WARP_GRANT_CAPABILITY = "continuous.ability.hand_warp_grant"
TANNUK_HAND_WARP_PREDICATES = (
    ObjectQuerySpec(zones=("hand",), types_all=("artifact",)),
    ObjectQuerySpec(zones=("hand",), types_all=("creature",), colors_all=("R",)),
)
SLIVER_HAND_WARP_PREDICATES = (
    ObjectQuerySpec(zones=("hand",), subtypes_all=("sliver",)),
)
CLOSED_HAND_WARP_PREDICATES = (
    TANNUK_HAND_WARP_PREDICATES,
    SLIVER_HAND_WARP_PREDICATES,
)


def _canonical_warp_spec(cost_text: str) -> FixedCastLifecycleSpec | None:
    if type(cost_text) is not str or not cost_text.strip():
        return None
    text = f"Warp {cost_text.strip()}"
    spec = compile_fixed_cast_lifecycle(
        material_line=text, oracle_line=text, line_index=0
    )
    if (
        spec is None
        or spec.kind is not FixedCastLifecycleKind.WARP
        or spec.cost_text != cost_text.strip().upper()
    ):
        return None
    return spec


@dataclass(frozen=True, slots=True)
class HandWarpGrantHandler:
    handler_id: str = HAND_WARP_GRANT_HANDLER
    schema_version: int = 1
    family: str = HAND_WARP_GRANT_CAPABILITY
    event: str = "characteristics.evaluate"
    rule_references: tuple[str, ...] = ("611.3a", "611.3b", "613.1f", "702.185a")
    capability_dependencies: tuple[str, ...] = (
        HAND_WARP_GRANT_CAPABILITY,
        FIXED_CAST_LIFECYCLE_CAPABILITY_ID,
    )

    def validate(self, descriptor: Mapping[str, Any]):
        exact_fields(
            descriptor,
            {"handler_id", "schema_version", "event", "predicates_any", "cost_text"},
            field="hand warp grant",
        )
        if (
            descriptor["handler_id"] != self.handler_id
            or descriptor["event"] != self.event
            or type(descriptor["schema_version"]) is not int
            or descriptor["schema_version"] != self.schema_version
        ):
            raise SemanticNodeError("Hand warp grant requires its closed handler and event")
        raw_predicates = descriptor["predicates_any"]
        if not isinstance(raw_predicates, list) or not raw_predicates:
            raise SemanticNodeError("Hand warp grant requires typed recipient predicates")
        predicates = tuple(ObjectQuerySpec.from_dict(item) for item in raw_predicates)
        if predicates not in CLOSED_HAND_WARP_PREDICATES:
            raise SemanticNodeError("Hand warp grant predicates are outside closed scopes")
        spec = _canonical_warp_spec(descriptor["cost_text"])
        if spec is None:
            raise SemanticNodeError("Hand warp grant requires a fixed ordinary Warp mana cost")
        return predicates, spec

    def may_affect_static_components(self, descriptor: Mapping[str, Any]) -> bool:
        self.validate(descriptor)
        return False

    def lower(self, descriptor: Mapping[str, Any], context: Any):
        self.validate(descriptor)
        return ()


def _card_matches_hand_predicate(host: Any, card: Any, predicate: ObjectQuerySpec) -> bool:
    data = host._effective_card_data(card)
    type_line = str(data.get("type_line") or "")
    card_types, subtypes, _ = host._type_parts(type_line)
    types_cf = {t.casefold() for t in card_types}
    subtypes_cf = {s.casefold() for s in subtypes}
    colors = {str(c).upper() for c in data.get("colors", ())}
    if predicate.types_all and not set(predicate.types_all) <= types_cf:
        return False
    if predicate.subtypes_all and not set(predicate.subtypes_all) <= subtypes_cf:
        return False
    if predicate.colors_all and not set(predicate.colors_all) <= colors:
        return False
    return True


def granted_hand_warp_specs(host: Any, card: Any) -> tuple[FixedCastLifecycleSpec, ...]:
    """Return live battlefield-granted Warp lifecycles for a card in its owner's hand."""
    if card.zone != "hand" or card.object_kind != "card":
        return ()
    semantics = getattr(host, "semantics", None)
    if semantics is None or not any(
        descriptor.get("handler_id") == HAND_WARP_GRANT_HANDLER
        for program in semantics.programs_for_event("characteristics.evaluate")
        for descriptor in program.handlers
    ):
        return ()
    handler = HandWarpGrantHandler()
    found: dict[str, FixedCastLifecycleSpec] = {}
    for source in host._semantic_event_sources(zones={"battlefield"}):
        if source.controller != card.owner or getattr(source, "phased_out", False):
            continue
        source_keys = host._effective_static_component_keys(source)
        for key in source_keys:
            program = semantics.get(key)
            if (
                program is None
                or program.event != "characteristics.evaluate"
                or not host.semantic_program_is_current_trusted(program)
            ):
                continue
            for descriptor in program.handlers:
                if descriptor.get("handler_id") != HAND_WARP_GRANT_HANDLER:
                    continue
                predicates, spec = handler.validate(descriptor)
                if any(_card_matches_hand_predicate(host, card, pred) for pred in predicates):
                    found.setdefault(spec.cost_text, spec)
    return tuple(found.values())
