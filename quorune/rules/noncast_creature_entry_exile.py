"""Replace non-cast creature battlefield entries with exile (CR 614.1c, 614.12, 616.1)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ..continuous_effect_model import ContinuousEffectDuration, ContinuousEffectError
from ..replacement.immutable import thaw_value
from ..replacement.model import ReplacementClass, ReplacementEffect
from ..replacement.operations import SetField


NONCAST_CREATURE_ENTRY_EXILE_CAPABILITY = "zone.entry.noncast_creature_exile_replacement"
NONCAST_CREATURE_ENTRY_EXILE_HANDLER = "replacement.zone.noncast-creature-entry-exile.v1"
NONCAST_CREATURE_ENTRY_EXILE_KIND = "resolution_noncast_creature_entry_exile"
NONCAST_CREATURE_ENTRY_EXILE_DEPENDENCIES = (
    NONCAST_CREATURE_ENTRY_EXILE_CAPABILITY,
    "zone.change.destination_replacement",
)


def noncast_creature_entry_exile_descriptor(*, nontoken_only: bool = True) -> dict[str, object]:
    if type(nontoken_only) is not bool:
        raise ValueError("Non-cast creature entry exile requires a boolean nontoken_only flag")
    return {
        "handler_id": NONCAST_CREATURE_ENTRY_EXILE_HANDLER,
        "schema_version": 1,
        "event": "zone.change",
        "nontoken_only": nontoken_only,
    }


@dataclass(frozen=True, slots=True)
class ResolvedNoncastCreatureEntryExile:
    """End-of-turn shield replacing non-cast creature entries with exile."""

    effect_id: str
    source_id: str
    timestamp: int
    nontoken_only: bool
    duration: ContinuousEffectDuration = ContinuousEffectDuration.UNTIL_END_OF_TURN

    def __post_init__(self) -> None:
        if (
            any(type(value) is not str or not value for value in (self.effect_id, self.source_id))
            or type(self.timestamp) is not int
            or self.timestamp < 0
            or type(self.nontoken_only) is not bool
            or self.duration is not ContinuousEffectDuration.UNTIL_END_OF_TURN
        ):
            raise ContinuousEffectError("Non-cast creature entry exile shield requires exact closed fields")

    def to_dict(self) -> dict[str, object]:
        return {
            "effect_kind": NONCAST_CREATURE_ENTRY_EXILE_KIND,
            "schema_version": 1,
            "effect_id": self.effect_id,
            "source_id": self.source_id,
            "timestamp": self.timestamp,
            "nontoken_only": self.nontoken_only,
            "duration": self.duration.value,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, object]) -> "ResolvedNoncastCreatureEntryExile":
        expected_fields = {
            "effect_kind", "schema_version", "effect_id", "source_id",
            "timestamp", "nontoken_only", "duration",
        }
        if (
            not isinstance(value, Mapping)
            or set(value) != expected_fields
            or value["effect_kind"] != NONCAST_CREATURE_ENTRY_EXILE_KIND
            or type(value["schema_version"]) is not int
            or value["schema_version"] != 1
        ):
            raise ContinuousEffectError("Non-cast creature entry exile shield journal fields are closed")
        return cls(
            value["effect_id"],
            value["source_id"],
            value["timestamp"],
            value["nontoken_only"],
            ContinuousEffectDuration(value["duration"]),
        )


@dataclass(frozen=True, slots=True)
class NoncastCreatureEntryExileHandler:
    handler_id: str = NONCAST_CREATURE_ENTRY_EXILE_HANDLER
    schema_version: int = 1
    family: str = "replacement.zone.noncast_creature_entry_exile"
    event: str = "zone.change"
    rule_references: tuple[str, ...] = ("111.6", "400.7", "608.2c", "614.1c", "614.12", "616.1")
    capability_dependencies: tuple[str, ...] = NONCAST_CREATURE_ENTRY_EXILE_DEPENDENCIES

    def validate(self, descriptor) -> bool:
        from ..semantic_runtime.component_registry import exact_fields
        from ..semantic_runtime.context import SemanticNodeError

        exact_fields(
            descriptor,
            {"handler_id", "schema_version", "event", "nontoken_only"},
            field="non-cast creature entry exile replacement",
        )
        if (
            descriptor["handler_id"] != self.handler_id
            or type(descriptor["schema_version"]) is not int
            or descriptor["schema_version"] != 1
            or descriptor["event"] != self.event
            or type(descriptor["nontoken_only"]) is not bool
            or thaw_value(descriptor) != noncast_creature_entry_exile_descriptor(
                nontoken_only=descriptor["nontoken_only"],
            )
        ):
            raise SemanticNodeError("Non-cast creature entry exile replacement identity changed")
        return descriptor["nontoken_only"]

    def lower(self, descriptor, context):
        self.validate(descriptor)
        return ()

    def source_replacement_effects(self, descriptor, *, source_ref, source_controller, component_id, source_context=None):
        self.validate(descriptor)
        return ()


def subject_is_noncast_creature(subject, *, nontoken_only: bool) -> bool:
    """Return True if a battlefield-bound subject is a creature that wasn't cast."""
    if subject.destination != "battlefield":
        return False
    if "creature" not in subject.object_types:
        return False
    if nontoken_only and not subject.is_card_object:
        return False
    # Permanent spells resolving from the stack were cast (CR 608.3); entries from
    # hand/graveyard/exile/library/battlefield-return were not cast.
    return subject.origin != "stack"


def noncast_creature_entry_exile_effect(
    *,
    effect_id: str,
    source_ref: str,
    subject,
    nontoken_only: bool,
) -> ReplacementEffect | None:
    if not subject_is_noncast_creature(subject, nontoken_only=nontoken_only):
        return None
    label = (
        "Exile nontoken creature instead of entering the battlefield"
        if nontoken_only
        else "Exile creature instead of entering the battlefield"
    )
    return ReplacementEffect(
        effect_id=f"{effect_id}:{subject.object_ref}",
        source_id=source_ref,
        event_kind="zone.change",
        replacement_class=ReplacementClass.OTHER,
        conditions={
            "destination": {"eq": "battlefield"},
            "object_ref": {"eq": subject.object_ref},
        },
        operations=(SetField("destination", "exile"),),
        label=label,
    )


def collect_noncast_creature_entry_exile_effects(host, subjects) -> tuple[ReplacementEffect, ...]:
    from ..card_program_faces import program_matches_face
    from ..semantic_runtime.self_entry_counters import program_static_component_is_applicable

    qualifying = [
        subject for subject in subjects
        if subject.destination == "battlefield" and "creature" in subject.object_types and subject.origin != "stack"
    ]
    if not qualifying:
        return ()
    effects: list[ReplacementEffect] = []

    # 1. Turn-scoped shields (Hallowed Moonlight, Mistcaller).
    for shield in host.state.continuous_effects or ():
        if not isinstance(shield, ResolvedNoncastCreatureEntryExile):
            continue
        for subject in qualifying:
            replacement = noncast_creature_entry_exile_effect(
                effect_id=shield.effect_id,
                source_ref=shield.source_id,
                subject=subject,
                nontoken_only=shield.nontoken_only,
            )
            if replacement is not None:
                effects.append(replacement)

    # 2. Static battlefield permanents (Containment Priest).
    handler = NoncastCreatureEntryExileHandler()
    for seat in host.active_seats:
        player = host.state.players.get(seat)
        if player is None:
            continue
        for object_id in player.zones["battlefield"]:
            source = host.state.cards.get(object_id)
            if source is None or source.phased_out or source.controller != seat:
                continue
            record = host.card_record(source)
            if record is None:
                continue
            for program in host.semantics.runtime_handler_programs_for_oracle(
                record.oracle_id, active_zone="battlefield", event="zone.change",
            ):
                if (
                    not host.semantic_program_is_current_trusted(program)
                    or not program_matches_face(record, program, source)
                    or not program_static_component_is_applicable(host, program, source)
                ):
                    continue
                for index, descriptor in enumerate(program.handlers):
                    if descriptor.get("handler_id") != NONCAST_CREATURE_ENTRY_EXILE_HANDLER:
                        continue
                    nontoken_only = handler.validate(descriptor)
                    for subject in qualifying:
                        replacement = noncast_creature_entry_exile_effect(
                            effect_id=f"{NONCAST_CREATURE_ENTRY_EXILE_HANDLER}:{source.ref}:{program.key}:{index}",
                            source_ref=source.ref,
                            subject=subject,
                            nontoken_only=nontoken_only,
                        )
                        if replacement is not None:
                            effects.append(replacement)
    return tuple(effects)


def commit_noncast_creature_entry_exile(host, *, source_ref: str, nontoken_only: bool, capability_registry=None):
    """Commit a turn-scoped non-cast creature entry exile shield (fail-closed if capability unregistered)."""
    from ..continuous_effect_state import commit_continuous_effect
    from ..errors import GameRuleError
    from .capabilities import load_default_capability_registry

    registry = load_default_capability_registry() if capability_registry is None else capability_registry
    if registry.capability(NONCAST_CREATURE_ENTRY_EXILE_CAPABILITY) is None:
        raise GameRuleError(f"Unsupported capability: {NONCAST_CREATURE_ENTRY_EXILE_CAPABILITY}")
    if type(source_ref) is not str or not source_ref or type(nontoken_only) is not bool:
        raise GameRuleError("Non-cast creature entry exile shield requires exact source and nontoken_only flag")
    shield = ResolvedNoncastCreatureEntryExile(
        effect_id=host._next_ref("NCE"),
        source_id=source_ref,
        timestamp=host._next_zone_timestamp(),
        nontoken_only=nontoken_only,
    )
    commit_continuous_effect(host.state, shield)
    return shield
