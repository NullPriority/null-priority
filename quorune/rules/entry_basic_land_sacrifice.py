"""Mandatory pre-entry land sacrifices and impossible payments (CR 614.1a, 614.6, 614.12–13)."""

from __future__ import annotations
from ..value_codec import record_to_dict as _value_record_to_dict

from collections.abc import Mapping
from dataclasses import dataclass

from ..replacement.immutable import thaw_value
from ..replacement.model import ReplacementClass, ReplacementEffect
from ..replacement.operations import ReserveZoneChange, SetField


ENTRY_LAND_SACRIFICE_CAPABILITY = "zone.entry.sacrifice_basic_subtype_or_graveyard"
ENTRY_LAND_SACRIFICE_HANDLER = "replacement.zone.entry-basic-land-sacrifice.v1"
ENTRY_LAND_SACRIFICE_FIELD = "entry_basic_land_sacrifice"
ENTRY_LAND_SACRIFICE_DEPENDENCIES = (
    ENTRY_LAND_SACRIFICE_CAPABILITY,
    "zone.change.destination_replacement",
)
BASIC_LAND_SUBTYPES = frozenset({"plains", "island", "swamp", "mountain", "forest"})


def entry_basic_land_sacrifice_descriptor(subtype: str, *, requires_untapped: bool = False) -> dict[str, object]:
    if type(requires_untapped) is not bool:
        raise ValueError("Entry sacrifice tap restriction must be boolean")
    if type(subtype) is not str or subtype not in BASIC_LAND_SUBTYPES:
        raise ValueError("Entry land sacrifice requires one canonical basic land subtype")
    return {
        "handler_id": ENTRY_LAND_SACRIFICE_HANDLER,
        "schema_version": 1,
        "event": "zone.change",
        "subtype": subtype,
        **({"requires_untapped": True} if requires_untapped else {}),
    }


def _eligible_land(host, card, actor, subtype, requires_untapped):
    if (card.zone != "battlefield" or card.controller != actor or card.phased_out
            or (requires_untapped and card.tapped)):
        return False
    types, subtypes, _ = host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))
    return "land" in types and subtype in subtypes


@dataclass(frozen=True, slots=True)
class EntryBasicLandSacrificeChoice:
    object_id: str
    ref: str
    incarnation: str
    actor: str
    subtype: str
    requires_untapped: bool = False

    def __post_init__(self) -> None:
        if type(self.requires_untapped) is not bool:
            raise ValueError("Entry sacrifice tap restriction must be boolean")
        if any(
            type(value) is not str or not value
            for value in (self.object_id, self.ref, self.incarnation, self.actor, self.subtype)
        ):
            raise ValueError("Entry land sacrifice choice requires exact object incarnation and actor")
        if self.subtype not in BASIC_LAND_SUBTYPES:
            raise ValueError("Entry land sacrifice choice requires a canonical basic land subtype")

    def to_dict(self) -> dict[str, object]:
        result = _value_record_to_dict(self, __class__)
        if not self.requires_untapped:
            del result["requires_untapped"]
        return result

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> "EntryBasicLandSacrificeChoice":
        fields = {"object_id", "ref", "incarnation", "actor", "subtype"}
        if isinstance(raw, Mapping) and raw.get("requires_untapped") is True:
            fields.add("requires_untapped")
        if not isinstance(raw, Mapping) or set(raw) != fields:
            raise ValueError("Entry land sacrifice choice fields are closed")
        return cls(**raw)

    def current_card(self, host):
        card = host.state.cards.get(self.object_id)
        if (
            card is None
            or card.object_id != self.object_id
            or card.zone != "battlefield"
            or card.ref != self.ref
            or card.logical_object_id != self.incarnation
        ):
            raise ValueError("The selected land sacrifice has left its captured battlefield incarnation")
        if not _eligible_land(host, card, self.actor, self.subtype, self.requires_untapped):
            raise ValueError("The selected permanent no longer meets the entry sacrifice requirements")
        return card


def paid_sacrifice_selection(event) -> EntryBasicLandSacrificeChoice | None:
    value = event.payload.get(ENTRY_LAND_SACRIFICE_FIELD)
    # Read historical unpaid plans, but never offer a voluntary decline.
    return None if value in (None, "decline", "unavailable") else EntryBasicLandSacrificeChoice.from_dict(value)


def require_prepared_sacrifice(parent, plan) -> EntryBasicLandSacrificeChoice:
    from ..zone_trigger_events import ZoneTransitionKind

    paid = paid_sacrifice_selection(parent.event)
    if (
        paid is None
        or plan.object_id != paid.object_id
        or plan.logical_object_id != paid.incarnation
        or plan.event.payload.get("object_ref") != paid.ref
        or plan.origin != "battlefield"
        or plan.requested_destination != "graveyard"
        or plan.state_revision != parent.state_revision
        or plan.transition_kind is not ZoneTransitionKind.SACRIFICE
        or plan.entry_basic_land_sacrifice is not None
    ):
        raise ValueError("Prepared entry sacrifice does not match its exact battlefield selection")
    return paid


@dataclass(frozen=True, slots=True)
class EntryBasicLandSacrificeHandler:
    handler_id: str = ENTRY_LAND_SACRIFICE_HANDLER
    schema_version: int = 1
    family: str = "replacement.zone.entry_basic_land_sacrifice"
    event: str = "zone.change"
    rule_references: tuple[str, ...] = ("118.11", "614.1a", "614.6", "614.12", "614.13a", "616.1", "701.21a")
    capability_dependencies: tuple[str, ...] = ENTRY_LAND_SACRIFICE_DEPENDENCIES

    def validate(self, descriptor) -> str:
        from ..semantic_runtime.component_registry import exact_fields
        from ..semantic_runtime.context import SemanticNodeError

        fields = {"handler_id", "schema_version", "event", "subtype"}
        untapped = descriptor.get("requires_untapped") is True
        if untapped:
            fields.add("requires_untapped")
        exact_fields(descriptor, fields, field="entry basic land sacrifice replacement")
        subtype = descriptor["subtype"]
        if (
            descriptor["handler_id"] != self.handler_id
            or type(descriptor["schema_version"]) is not int
            or descriptor["schema_version"] != 1
            or descriptor["event"] != self.event
            or type(subtype) is not str
            or subtype not in BASIC_LAND_SUBTYPES
            or thaw_value(descriptor) != entry_basic_land_sacrifice_descriptor(subtype, requires_untapped=untapped)
        ):
            raise SemanticNodeError("Entry basic land sacrifice replacement identity changed")
        return subtype

    def lower(self, descriptor, context):
        self.validate(descriptor)
        return ()

    def subject_replacement_effects(self, descriptor, *, subject, component_id):
        self.validate(descriptor)
        return ()


def entry_basic_land_sacrifice_options(
    host, subject, *, subtype: str, component_id: str, requires_untapped: bool = False,
    simultaneous: bool = False,
) -> tuple[ReplacementEffect, ...]:
    actor = subject.destination_controller
    if actor not in host.state.players:
        return ()
    candidates = []
    for object_id in host.state.players[actor].zones["battlefield"]:
        if object_id == subject.object_id:
            continue
        card = host.state.cards.get(object_id)
        if card is not None and _eligible_land(host, card, actor, subtype, requires_untapped):
            candidates.append(card)
    conditions = {
        "destination": {"eq": "battlefield"},
        "object_ref": {"eq": subject.object_ref},
        ENTRY_LAND_SACRIFICE_FIELD: {"eq": None},
    }
    # A tap can remove an offer and move a different land into its index.
    # Bind the new restriction to a public battlefield ref and zone timestamp.
    choices = [
        (
            EntryBasicLandSacrificeChoice(
                card.object_id, card.ref, card.logical_object_id, actor, subtype, requires_untapped,
            ).to_dict(),
            f"Sacrifice {card.printed_name} ({card.ref})",
            f"{card.ref}:{card.zone_timestamp}" if requires_untapped else None,
        )
        for card in sorted(candidates, key=lambda item: item.ref)
    ]
    # A batch may exhaust this payment while applying a sibling's replacement.
    # The batch owner exposes the fallback only once no legal payment remains.
    if not choices or simultaneous:
        choices.append(("unavailable", "No eligible sacrifice. Put this land into its owner's graveyard",
                        "unavailable"))
    return tuple(
        ReplacementEffect(
            effect_id=f"{ENTRY_LAND_SACRIFICE_HANDLER}:{subject.object_ref}:{component_id}:{key or index}",
            source_id=subject.object_ref,
            event_kind="zone.change",
            replacement_class=ReplacementClass.OTHER,
            conditions=conditions,
            label=label,
            operations=(
                SetField(ENTRY_LAND_SACRIFICE_FIELD, selection),
                *(
                    (SetField("destination", "graveyard"),)
                    if selection == "unavailable"
                    else (ReserveZoneChange((selection["object_id"],)),)
                ),
            ),
        )
        for index, (selection, label, key) in enumerate(choices)
    )


def entry_sacrifice_field(effect):
    return next((op for op in effect.operations
                 if isinstance(op, SetField) and op.field == ENTRY_LAND_SACRIFICE_FIELD), None)


def available_entry_sacrifices(batch, effects):
    """Exclude simultaneous moves and payments already reserved by other entrants."""
    scopes = {event.payload["object_ref"]: event.entry_scope for event in batch.events
              if event.kind == "zone.change" and event.entry_scope is not None and "object_ref" in event.payload}
    if not scopes:
        return effects
    removed = set()
    payable = set()
    fallbacks = []
    for effect in effects:
        scope = scopes.get(effect.source_id)
        if scope is None or (field := entry_sacrifice_field(effect)) is None:
            continue
        if field.value in ("unavailable", "decline"):
            fallbacks.append(effect)
        elif scope.eligible_zone_choices((field.value["object_id"],)):
            payable.add(effect.source_id)
        else:
            removed.add(effect.effect_id)
    removed.update(effect.effect_id for effect in fallbacks if effect.source_id in payable)
    return tuple(effect for effect in effects if effect.effect_id not in removed)


def competing_entry_sacrifices(choices, by_id):
    """A player can select which entrant pays first when the same land could pay for either."""
    used = set()
    for choice in choices:
        candidates = {field.value["object_id"] for key in choice.options
                      if (field := entry_sacrifice_field(by_id[key])) is not None
                      and isinstance(field.value, Mapping)}
        if used.intersection(candidates):
            return True
        used.update(candidates)
    return False


def collect_entry_basic_land_sacrifice_effects(host, subjects, *, prospective_objects=None) -> tuple[ReplacementEffect, ...]:
    from ..card_program_faces import program_matches_face
    from ..semantic_runtime.self_entry_counters import program_static_component_is_applicable

    handler = EntryBasicLandSacrificeHandler()
    subjects = tuple(subjects)
    effects: list[ReplacementEffect] = []
    for subject in subjects:
        if subject.destination != "battlefield" or subject.destination_controller is None:
            continue
        source = (prospective_objects or {}).get(subject.object_id) or host.state.cards.get(subject.object_id)
        record = host.card_record(source) if source is not None else None
        if record is None:
            continue
        for program in host.semantics.runtime_handler_programs_for_oracle(
            record.oracle_id, active_zone="all", event="zone.change",
        ):
            if (
                not host.semantic_program_is_current_trusted(program)
                or not program_matches_face(record, program, source)
                or not program_static_component_is_applicable(
                    host, program, source,
                    prospective_zone="battlefield",
                    prospective_controller=subject.destination_controller,
                )
            ):
                continue
            for index, descriptor in enumerate(program.handlers):
                if descriptor.get("handler_id") != ENTRY_LAND_SACRIFICE_HANDLER:
                    continue
                subtype = handler.validate(descriptor)
                effects.extend(entry_basic_land_sacrifice_options(
                    host, subject, subtype=subtype, component_id=f"{program.key}:{index}",
                    requires_untapped=descriptor.get("requires_untapped", False),
                    simultaneous=len(subjects) > 1,
                ))
    return tuple(effects)
