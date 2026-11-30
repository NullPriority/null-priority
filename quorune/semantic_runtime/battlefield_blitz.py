from __future__ import annotations

"""Source-bound grants and reductions for casting at a Blitz cost."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..card_program_faces import program_matches_face
from ..card_programs.admission import program_has_complete_card_program_admission
from ..entry_copy import copiable_oracle_id
from .component_registry import exact_fields
from .context import SemanticNodeError


BLITZ_CAST_COST_EVENT = "spell.cast.blitz.cost"
BLITZ_GRANT_CAPABILITY = "casting.lifecycle.battlefield_blitz_grant"
BLITZ_REDUCTION_CAPABILITY = "casting.cost.blitz_commander_history_reduction"
GRANTED_BLITZ_FIELD = "granted_blitz"


class BattlefieldBlitzKind(str, Enum):
    PRINTED_COST_GRANT = "printed_cost_grant"
    COMMANDER_HISTORY_REDUCTION = "commander_history_reduction"


@dataclass(frozen=True, slots=True)
class BattlefieldBlitzSpec:
    kind: BattlefieldBlitzKind
    amount: int

    def __post_init__(self) -> None:
        if (not isinstance(self.kind, BattlefieldBlitzKind)
                or type(self.amount) is not int or self.amount < 1):
            raise ValueError("Battlefield Blitz declarations require a fixed positive integer")


@dataclass(frozen=True, slots=True)
class BattlefieldBlitzHandler:
    kind: BattlefieldBlitzKind
    schema_version: int = 1
    event: str = BLITZ_CAST_COST_EVENT

    @property
    def handler_id(self) -> str:
        return f"rule.spell.blitz.{self.kind.value}.v1"

    @property
    def family(self) -> str:
        if self.kind is BattlefieldBlitzKind.PRINTED_COST_GRANT:
            return BLITZ_GRANT_CAPABILITY
        return BLITZ_REDUCTION_CAPABILITY

    @property
    def capability_dependencies(self) -> tuple[str, ...]:
        return (self.family,)

    @property
    def rule_references(self) -> tuple[str, ...]:
        if self.kind is BattlefieldBlitzKind.PRINTED_COST_GRANT:
            return ("400.7b", "601.2b", "601.4", "611.3d", "702.152a", "702.152b")
        return ("601.2f", "702.152b", "903.8")

    def descriptor(self, amount: int) -> dict:
        self.validate_amount(amount)
        return {
            "handler_id": self.handler_id,
            "schema_version": self.schema_version,
            "event": self.event,
            "requires_complete_card_program": True,
            "amount": amount,
        }

    def validate_amount(self, amount: int) -> BattlefieldBlitzSpec:
        try:
            return BattlefieldBlitzSpec(self.kind, amount)
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc

    def validate(self, descriptor: Mapping) -> BattlefieldBlitzSpec:
        exact_fields(
            descriptor,
            {"handler_id", "schema_version", "event", "requires_complete_card_program", "amount"},
            field="battlefield Blitz cost",
        )
        if (descriptor["handler_id"] != self.handler_id
                or type(descriptor["schema_version"]) is not int
                or descriptor["schema_version"] != self.schema_version
                or descriptor["event"] != self.event
                or descriptor["requires_complete_card_program"] is not True):
            raise SemanticNodeError("Battlefield Blitz requires a current complete static ability")
        return self.validate_amount(descriptor["amount"])

    def lower(self, descriptor, context) -> tuple[BattlefieldBlitzSpec, ...]:
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class CurrentBlitzSource:
    spec: BattlefieldBlitzSpec
    logical_object_id: str
    program_key: str


def current_battlefield_blitz_sources(host, seat: str) -> tuple[CurrentBlitzSource, ...]:
    """Discover only current trusted layer-6 rules of this caster's sources."""
    if not host.semantics.programs_for_event(BLITZ_CAST_COST_EVENT):
        return ()
    from .static_cast_rules import default_static_cast_rule_registry

    registry = default_static_cast_rule_registry()
    current = host._effective_static_component_key_map()
    found = []
    for source in host._semantic_event_sources(zones={"battlefield"}):
        if source.controller != seat or source.zone != "battlefield" or source.phased_out:
            continue
        keys = current.get(source.object_id, ())
        if not keys:
            continue
        record = host.card_record(source)
        if record is None:
            continue
        programs = host.semantics.runtime_handler_programs_for_oracle(
            copiable_oracle_id(source), active_zone="battlefield", event=BLITZ_CAST_COST_EVENT,
        )
        for program in programs:
            if (program.key not in keys or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
                    or not program_matches_face(record, program, source)
                    or not program_has_complete_card_program_admission(program)
                    or not host.semantic_program_is_current_trusted(program)):
                continue
            for descriptor in program.handlers:
                handler = registry.describe(descriptor["handler_id"])
                if handler is not None and handler["event"] == BLITZ_CAST_COST_EVENT:
                    for spec in registry.lower(descriptor, None):
                        found.append(CurrentBlitzSource(spec, source.logical_object_id, program.key))
    return tuple(found)
