"""Live static component for the hand-only Elemental evoke grant."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .component_registry import exact_fields
from .context import SemanticNodeError


@dataclass(frozen=True, slots=True)
class ElementalEvokeGrant:
    """The only accepted grant is a fixed four-generic alternate cost from hand."""

    generic_mana: int = 4


@dataclass(frozen=True, slots=True)
class BattlefieldEvokeGrantHandler:
    handler_id: str = "rule.spell.evoke.elemental-from-hand.v1"
    schema_version: int = 1
    family: str = "casting.evoke.granted_from_hand_type_filter"
    event: str = "spell.cast.evoke.cost"
    rule_references: tuple[str, ...] = ("400.7a", "601.2b", "601.2f", "702.74a")
    capability_dependencies: tuple[str, ...] = (
        "casting.evoke.granted_from_hand_type_filter", "casting.evoke.fixed_mana",
    )

    def descriptor(self) -> dict[str, Any]:
        from ..rules.ashling_the_limitless import grant_static_spec

        return {"handler_id": self.handler_id, "schema_version": self.schema_version,
                "event": self.event, "requires_complete_card_program": True,
                "grant": grant_static_spec()}

    def validate(self, descriptor: Mapping[str, Any]) -> ElementalEvokeGrant:
        expected = self.descriptor()
        exact_fields(descriptor, set(expected), field="Elemental evoke grant")
        grant = descriptor["grant"]
        if (not isinstance(grant, Mapping) or descriptor != expected
                or type(descriptor["schema_version"]) is not int
                or descriptor["requires_complete_card_program"] is not True
                or type(grant["schema_version"]) is not int
                or grant["permanent_only"] is not True
                or type(grant["requirements"]["GENERIC"]) is not int):
            raise SemanticNodeError("Evoke requires the complete fixed hand-only Elemental grant")
        return ElementalEvokeGrant()

    def lower(self, descriptor, context) -> tuple[ElementalEvokeGrant, ...]:
        return (self.validate(descriptor),)


def current_elemental_evoke_sources(host, seat: str):
    from .battlefield_cascade_grants import current_battlefield_keyword_grants

    handler = BattlefieldEvokeGrantHandler()
    if not host.semantics.programs_for_event(handler.event):
        return []
    return [source for source, _, _ in current_battlefield_keyword_grants(
        host, seat, handler, include_copies=True,
    )]
