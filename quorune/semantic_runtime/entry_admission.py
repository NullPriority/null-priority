from __future__ import annotations

"""Read absolute battlefield-entry rules before preparing the proposed move."""

from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache

from ..ability_fragments import static_component_keys
from ..continuous_effect_model import ContinuousObjectIdentity
from ..replacement.immutable import thaw_value
from .component_registry import RuntimeComponentRegistry
from .context import SemanticNodeError
from .current_ability_components import program_has_current_ability_fragments


ENTRY_ADMISSION_CAPABILITY = "zone.enter.creature_card_origin_prohibition"
ENTRY_ADMISSION_HANDLER = "rule.battlefield-entry.creature-card-origin-prohibition.v1"
ENTRY_ADMISSION_EVENT = "battlefield.entry.admission"
_RESTRICTED_ORIGINS = frozenset({"graveyard", "library"})


def creature_card_entry_prohibition_descriptor() -> dict:
    return {
        "handler_id": ENTRY_ADMISSION_HANDLER,
        "schema_version": 1,
        "event": ENTRY_ADMISSION_EVENT,
        "source_zones": ["graveyard", "library"],
        "card_type": "creature",
    }


@dataclass(frozen=True, slots=True)
class CreatureCardEntryProhibitionHandler:
    handler_id: str = ENTRY_ADMISSION_HANDLER
    schema_version: int = 1
    family: str = "rule.zone.battlefield-entry-prohibition"
    event: str = ENTRY_ADMISSION_EVENT
    rule_references: tuple[str, ...] = ("101.2", "101.3", "611.3b", "614.17c", "701.40f", "701.58f")
    capability_dependencies: tuple[str, ...] = (ENTRY_ADMISSION_CAPABILITY,)

    def validate(self, descriptor):
        if (not isinstance(descriptor, Mapping) or type(descriptor.get("schema_version")) is not int
                or thaw_value(descriptor) != creature_card_entry_prohibition_descriptor()):
            raise SemanticNodeError("Entry prohibition requires the exact creature-card and origin rule")

    def may_affect_static_components(self, descriptor):
        return False

    def lower(self, descriptor, context):
        self.validate(descriptor)
        return ()


@lru_cache(maxsize=1)
def default_entry_admission_registry():
    return RuntimeComponentRegistry((CreatureCardEntryProhibitionHandler(),)).freeze()


@dataclass(frozen=True, slots=True)
class BattlefieldEntryAdmission:
    """The original physical card, source zone and attempt at one event boundary."""

    subject: ContinuousObjectIdentity
    origin: str
    face_down: bool
    prohibited: bool

    def __post_init__(self):
        if (not isinstance(self.subject, ContinuousObjectIdentity) or self.origin not in _RESTRICTED_ORIGINS
                or type(self.face_down) is not bool or type(self.prohibited) is not bool):
            raise ValueError("Entry admission requires its original card and attempt form")

    def matches(self, *, object_id, logical_object_id, origin, destination):
        return (
            self.subject == ContinuousObjectIdentity(object_id, logical_object_id)
            and self.origin == origin and destination == "battlefield"
        )


def _current_prohibition(host) -> bool:
    semantics = getattr(host, "semantics", None)
    programs = getattr(semantics, "programs_for_event", None)
    if not callable(programs) or not programs(ENTRY_ADMISSION_EVENT):
        return False
    handler = CreatureCardEntryProhibitionHandler()
    for source in host._semantic_event_sources(zones={"battlefield"}):
        if source.zone != "battlefield" or source.phased_out or source.controller not in host.active_seats:
            continue
        data = host._effective_card_data(source)
        for key in static_component_keys(data.get("ability_fragments", ())):
            program = semantics.get(key)
            if (program is None or program.event != ENTRY_ADMISSION_EVENT or program.active_zone != "battlefield"
                    or not program_has_current_ability_fragments(program, data)
                    or not host.semantic_program_is_current_trusted(program)):
                continue
            for descriptor in program.handlers:
                handler.validate(descriptor)
                return True
    return False


def battlefield_entry_admission(host, card, destination, *, face_down=False):
    """Classify the source-zone card before prospective copy, type or entry costs."""

    if destination != "battlefield" or card.zone not in _RESTRICTED_ORIGINS or not card.is_card_object:
        return None
    prohibited = _current_prohibition(host) and (
        face_down or _source_zone_creature(host, card)
    )
    return BattlefieldEntryAdmission(
        ContinuousObjectIdentity(card.object_id, card.logical_object_id), card.zone, face_down, prohibited,
    )


def _source_zone_creature(host, card):
    from ..card_program_faces import prospective_face_view

    record = host.card_record(card)
    if record is not None and record.layout in {"modal_dfc", "transform"} and record.faces:
        card = prospective_face_view(record, card, str(record.faces[0].get("name") or ""))
    type_line = str(host._effective_card_data(card).get("type_line") or "")
    return "creature" in host._type_parts(type_line)[0]


def creature_card_entry_is_prohibited(host, card, *, face_down=False) -> bool:
    admission = battlefield_entry_admission(host, card, "battlefield", face_down=face_down)
    return admission is not None and admission.prohibited


def prohibited_revealed_library_entry_refs(host, actor, effect):
    from ..library_battlefield_model import (
        uses_revealed_creature_and_land_entry, validate_library_battlefield_effect,
    )

    from ..rules.revealed_land_hand import valid

    if uses_revealed_creature_and_land_entry(effect):
        validate_library_battlefield_effect(effect)
    elif not isinstance(effect, Mapping) or not valid(effect, actor):
        return frozenset()
    if effect["player"] != actor or not _current_prohibition(host):
        return frozenset()
    revealed = host.state.players[actor].zones["library"][-effect["look_count"]:]
    return frozenset(
        card.ref for object_id in revealed
        if (card := host.state.cards[object_id]).is_card_object and _source_zone_creature(host, card)
    )
