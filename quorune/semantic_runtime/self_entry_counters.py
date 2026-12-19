from __future__ import annotations

from dataclasses import dataclass,replace
from typing import Any, Mapping, Sequence

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..card_program_faces import program_matches_face, prospective_face_view
from ..commander_cast_count_model import COMMANDER_CAST_COUNT_CAPABILITY
from ..entry_counter_model import (
    COMMANDER_HISTORY_LOYALTY_ENTRY_CAPABILITY,
    DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID,
    INSTANT_SORCERY_LOYALTY_ENTRY_CAPABILITY,
    CURRENT_LIFE_ENTRY_COUNTER_CAPABILITY,
    CAST_REVIVAL_ENTRY_CAPABILITY,
    DynamicEntryCounterCalculation,
    PUBLIC_MAXIMUM_ENTRY_COUNTER_CAPABILITY,
    PUBLIC_MAXIMUM_ENTRY_COUNTER_NAMES,
    ENTRY_CREATURE_VALUE_CAPABILITY,
    ENTRY_CREATURE_VALUE_SOURCES,
    EXILED_MANA_VALUE_ENTRY_COUNTER_CAPABILITY,
    DynamicEntryCounterAmountSpec,
    DynamicEntryCounterValueSource,
    EntryCounterError,
)
from ..entry_counters import dynamic_entry_counter_amount
from ..replacement_effects import (
    CreateAffectedObjectCounter,
    SetField,
    ReplacementClass,
    ReplacementEffect,
)
from .component_registry import exact_fields
from .context import SemanticNodeError
from .zone_replacement_model import (
    ZoneChangeReplacementContext,
    ZoneChangeSubjectSnapshot,
    ZoneDestinationIntent,
)


SELF_ENTRY_COUNTER_HANDLER_ID = "replacement.zone.self-entry-counter.v1"
ENTRY_COUNTER_TRANSFER_HANDLER_ID = "zone.entry.permanent-counter-transfer.v1"
CHOSEN_ENTRY_COUNTER_TRANSFER_HANDLER_ID = "zone.entry.chosen-permanent-counter-transfer.v1"
ENTRY_COUNTER_TRANSFER_DEPENDENCIES = (
    "counter.removal.all_effect", "counter.placement.quantity_replacement",
    "zone.change.destination_replacement",
)


@dataclass(frozen=True, slots=True)
class EntryCounterTransferHandler:
    handler_id: str = ENTRY_COUNTER_TRANSFER_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.zone.entry-counter-transfer"
    event: str = "zone.change"
    rule_references: tuple[str, ...] = ("122.6", "614.1c", "614.12", "616.1")
    capability_dependencies: tuple[str, ...] = ENTRY_COUNTER_TRANSFER_DEPENDENCIES

    def validate(self, descriptor):
        exact_fields(descriptor, {"handler_id", "schema_version", "event"}, field="entry counter transfer")
        if (descriptor["handler_id"] != self.handler_id or descriptor["event"] != self.event
                or type(descriptor["schema_version"]) is not int or descriptor["schema_version"] != self.schema_version):
            raise SemanticNodeError("Entry counter transfer requires the exact version-one entry component")
        return self

    def lower(self, descriptor, context):
        self.validate(descriptor)
        return ()

    def subject_replacement_effects(self, descriptor, *, subject, component_id, host, simultaneous_departures=()):
        self.validate(descriptor)
        if subject.destination != "battlefield" or subject.origin == "battlefield":
            return ()
        if host is None or subject.destination_controller not in host.active_seats:
            raise SemanticNodeError("Entry counter transfer requires a live destination controller")
        from ..counter_removal import entry_counter_objects, snapshot_all_permanent_counter_removals
        from ..replacement.counted_entry_counters import TransferEntryCounters

        objects = entry_counter_objects(host, subject.destination_controller)
        removals = tuple(sorted(snapshot_all_permanent_counter_removals(host, objects=objects), key=lambda row: row.key))
        if not removals:
            return ()
        operation = TransferEntryCounters(subject.object_ref, subject.destination_controller, removals)
        return (ReplacementEffect(
            effect_id=f"{self.handler_id}:{subject.object_ref}:{component_id}",
            source_id=subject.object_ref, event_kind=self.event, replacement_class=ReplacementClass.OTHER,
            conditions={"destination": {"eq": "battlefield"}, "object_ref": {"eq": subject.object_ref}},
            operations=(operation,), label=f"{subject.object_ref}: transfer permanent counters on entry",
        ),)


@dataclass(frozen=True, slots=True)
class ChosenEntryCounterTransferHandler(EntryCounterTransferHandler):
    handler_id: str = CHOSEN_ENTRY_COUNTER_TRANSFER_HANDLER_ID

    def subject_replacement_effects(self, descriptor, *, subject, component_id, host, simultaneous_departures=()):
        self.validate(descriptor)
        if subject.destination != "battlefield" or subject.origin == "battlefield":
            return ()
        if host is None or subject.destination_controller not in host.active_seats:
            raise SemanticNodeError("Chosen entry counter transfer requires a live destination controller")
        from ..counter_removal import entry_counter_objects, snapshot_all_permanent_counter_removals
        from ..replacement.counted_entry_counters import ChosenTransferEntryCounters

        reachable = entry_counter_objects(host, subject.destination_controller)
        types = {"artifact", "creature", "enchantment"}
        candidates = tuple(sorted(
            (card.ref, card.object_id) for card in host.state.cards.values()
            if card.object_id in reachable
            and types.intersection(host._effective_type_parts(card)[0])
        ))
        objects = {object_id for _, object_id in candidates}
        removals = tuple(sorted(
            snapshot_all_permanent_counter_removals(host, objects=objects),
            key=lambda row: row.key,
        ))
        if not removals:
            return ()
        operation = ChosenTransferEntryCounters(subject.object_ref, subject.destination_controller, candidates, removals)
        return (ReplacementEffect(
            effect_id=f"{self.handler_id}:{subject.object_ref}:{component_id}",
            source_id=subject.object_ref, event_kind=self.event, replacement_class=ReplacementClass.OTHER,
            conditions={"destination": {"eq": "battlefield"}, "object_ref": {"eq": subject.object_ref}},
            operations=(operation,), optional=True,
            label=f"{subject.object_ref}: choose permanents to remove counters from",
        ),)


def entry_counter_transfer_runtime_dependencies(program):
    handlers = {handler.handler_id: handler for handler in (EntryCounterTransferHandler(), ChosenEntryCounterTransferHandler())}
    descriptors = tuple(row for row in program.handlers if row.get("handler_id") in handlers)
    if not descriptors:
        return ()
    if (len(program.handlers) != 1 or (program.event, program.active_zone) != ("zone.change", "all")
            or program.target_schema is not None or program.cost_schema is not None or program.effects
            or program.event_condition is not None or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError("Entry counter transfer needs its original untargeted intrinsic component")
    handlers[descriptors[0]["handler_id"]].validate(descriptors[0])
    return ENTRY_COUNTER_TRANSFER_DEPENDENCIES


@dataclass(frozen=True, slots=True)
class SelfEntryCounterNode:
    counter_name: str
    amount: int
    optional: bool
    rule_id: str

    def __post_init__(self) -> None:
        if type(self.counter_name) is not str:
            raise SemanticNodeError("Self-entry counter name must be a string")
        name = " ".join(self.counter_name.casefold().split())
        if not name:
            raise SemanticNodeError("Self-entry counter name must be nonempty")
        if type(self.amount) is not int or self.amount < 1:
            raise SemanticNodeError(
                "Self-entry counter amount must be a positive integer"
            )
        if type(self.optional) is not bool:
            raise SemanticNodeError("Self-entry counter optional must be boolean")
        if type(self.rule_id) is not str or not self.rule_id.strip():
            raise SemanticNodeError("Self-entry counter requires rule identity")
        object.__setattr__(self, "counter_name", name)


@dataclass(frozen=True, slots=True)
class SelfEntryCounterHandler:
    handler_id: str = SELF_ENTRY_COUNTER_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.zone.self-entry-counter"
    event: str = "zone.change"
    rule_references: tuple[str, ...] = (
        "122.6",
        "614.1c",
        "614.12",
        "614.16",
        "616.1",
    )
    capability_dependencies: tuple[str, ...] = (
        "counter.placement.quantity_replacement",
    )

    def validate(self, descriptor: Mapping[str, Any]) -> SelfEntryCounterNode:
        exact_fields(
            descriptor,
            {
                "handler_id",
                "schema_version",
                "event",
                "counter_name",
                "amount",
                "optional",
                "rule_id",
            },
            field="self-entry counter handler",
        )
        if descriptor["handler_id"] != self.handler_id:
            raise SemanticNodeError("Self-entry counter handler identity changed")
        if type(descriptor['schema_version']) is not int or descriptor["schema_version"] != self.schema_version:
            raise SemanticNodeError("Unsupported self-entry counter schema version")
        if descriptor["event"] != self.event:
            raise SemanticNodeError("Self-entry counter must handle zone changes")
        return SelfEntryCounterNode(
            counter_name=descriptor["counter_name"],
            amount=descriptor["amount"],
            optional=descriptor["optional"],
            rule_id=descriptor["rule_id"],
        )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: ZoneChangeReplacementContext,
    ) -> tuple[ZoneDestinationIntent, ...]:
        self.validate(descriptor)
        return ()

    def subject_replacement_effect(
        self,
        descriptor: Mapping[str, Any],
        *,
        subject: ZoneChangeSubjectSnapshot,
        component_id: str,
    ) -> ReplacementEffect:
        node = self.validate(descriptor)
        if subject.destination_controller is None:
            raise SemanticNodeError(
                "Battlefield self-entry counters require a destination controller"
            )
        if not component_id:
            raise SemanticNodeError(
                "Self-entry counters require stable component identity"
            )
        return ReplacementEffect(
            effect_id=f"{self.handler_id}:{subject.object_ref}:{component_id}",
            source_id=subject.object_ref,
            event_kind=self.event,
            replacement_class=ReplacementClass.OTHER,
            conditions={
                "destination": {"eq": "battlefield"},
                "object_ref": {"eq": subject.object_ref},
            },
            operations=(
                CreateAffectedObjectCounter(
                    counter_name=node.counter_name,
                    amount=node.amount,
                    placing_player=subject.destination_controller,
                    source_ref=subject.object_ref,
                    sequence=0,
                ),
            ),
            optional=node.optional,
            label=(
                f"{subject.object_ref}: enter with {node.amount} "
                f"{node.counter_name} counter(s)"
            ),
        )


@dataclass(frozen=True,slots=True)
class SelfTappedCounterEntryHandler(SelfEntryCounterHandler):
    handler_id: str='replacement.zone.self-tapped-counter-entry.v2'
    schema_version: int=2
    capability_dependencies: tuple[str,...]=('counter.placement.quantity_replacement','zone.entry.tapped_state')

    def subject_replacement_effect(self,descriptor,*,subject,component_id):
        effect=super(SelfTappedCounterEntryHandler,self).subject_replacement_effect(descriptor,subject=subject,component_id=component_id)
        return replace(effect,operations=(SetField('tapped',True),*effect.operations))


def typed_dynamic_entry_counter_runtime_dependencies(program):
    handler = DynamicSelfEntryCounterHandler()
    required = set()
    for descriptor in program.handlers:
        if descriptor.get("handler_id") != DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID:
            continue
        source = handler.validate(descriptor).amount_spec.value_source
        if source is DynamicEntryCounterValueSource.CONTROLLER_COMMANDER_CAST_COUNT:
            required.update((COMMANDER_HISTORY_LOYALTY_ENTRY_CAPABILITY, COMMANDER_CAST_COUNT_CAPABILITY))
        if source is DynamicEntryCounterValueSource.CONTROLLER_INSTANT_SORCERY_CASTS:
            required.update((INSTANT_SORCERY_LOYALTY_ENTRY_CAPABILITY, "condition.history.fixed_public_query"))
        if source is DynamicEntryCounterValueSource.CONTROLLER_LIFE_TOTAL:
            required.add(CURRENT_LIFE_ENTRY_COUNTER_CAPABILITY)
        if source is DynamicEntryCounterValueSource.CAST_BY_ENTRY_CONTROLLER:
            required.add(CAST_REVIVAL_ENTRY_CAPABILITY)
        if source in PUBLIC_MAXIMUM_ENTRY_COUNTER_NAMES:
            required.add(PUBLIC_MAXIMUM_ENTRY_COUNTER_CAPABILITY)
        if source in ENTRY_CREATURE_VALUE_SOURCES:
            required.add(ENTRY_CREATURE_VALUE_CAPABILITY)
        if source is DynamicEntryCounterValueSource.MAX_EXILED_CARD_MANA_VALUE:
            required.add(EXILED_MANA_VALUE_ENTRY_COUNTER_CAPABILITY)
    return tuple(sorted(required))


@dataclass(frozen=True, slots=True)
class DynamicSelfEntryCounterNode:
    counter_name: str
    amount_spec: DynamicEntryCounterAmountSpec
    rule_id: str

    def __post_init__(self) -> None:
        if type(self.counter_name) is not str:
            raise SemanticNodeError(
                "Dynamic self-entry counter name must be a string"
            )
        name = " ".join(self.counter_name.casefold().split())
        if not name:
            raise SemanticNodeError(
                "Dynamic self-entry counter name must be nonempty"
            )
        if not isinstance(self.amount_spec, DynamicEntryCounterAmountSpec):
            raise SemanticNodeError(
                "Dynamic self-entry counter amount must be typed"
            )
        if type(self.rule_id) is not str or not self.rule_id.strip():
            raise SemanticNodeError(
                "Dynamic self-entry counter requires rule identity"
            )
        object.__setattr__(self, "counter_name", name)


@dataclass(frozen=True, slots=True)
class DynamicSelfEntryCounterHandler:
    handler_id: str = DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.zone.dynamic-self-entry-counter"
    event: str = "zone.change"
    rule_references: tuple[str, ...] = (
        "107.3m",
        "122.6",
        "614.1c",
        "614.12",
        "614.16",
        "616.1",
        "702.138b",
        "702.138c",
    )
    capability_dependencies: tuple[str, ...] = (
        "counter.producer.dynamic_self_entry",
    )

    def validate(
        self,
        descriptor: Mapping[str, Any],
    ) -> DynamicSelfEntryCounterNode:
        complete={'requires_complete_card_program'} if 'requires_complete_card_program' in descriptor else set()
        if complete and descriptor['requires_complete_card_program'] is not True:
            raise SemanticNodeError('Complete-card entry-counter admission must be true')
        exact_fields(
            descriptor,
            {
                "handler_id",
                "schema_version",
                "event",
                "counter_name",
                "amount_spec",
                "rule_id",
            } | complete,
            field="dynamic self-entry counter handler",
        )
        if descriptor["handler_id"] != self.handler_id:
            raise SemanticNodeError(
                "Dynamic self-entry counter handler identity changed"
            )
        if type(descriptor['schema_version']) is not int or descriptor["schema_version"] != self.schema_version:
            raise SemanticNodeError(
                "Unsupported dynamic self-entry counter schema version"
            )
        if descriptor["event"] != self.event:
            raise SemanticNodeError(
                "Dynamic self-entry counter must handle zone changes"
            )
        try:
            amount_spec = DynamicEntryCounterAmountSpec.from_dict(
                descriptor["amount_spec"]
            )
        except (EntryCounterError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        if amount_spec.value_source is DynamicEntryCounterValueSource.CONTROLLER_INSTANT_SORCERY_CASTS and (
            descriptor["counter_name"] != "loyalty" or descriptor["rule_id"] != "614.1c"
        ):
            raise SemanticNodeError("Spell-cast entry counts require the additional-loyalty instruction")
        if amount_spec.mana_color is not None and not complete:
            raise SemanticNodeError('Paid-color entry counters require complete-card admission')
        if amount_spec.value_source is DynamicEntryCounterValueSource.CONTROLLER_COMMANDER_CAST_COUNT and (
            not complete or descriptor["counter_name"] != "loyalty" or descriptor["rule_id"] != "614.1c"
        ):
            raise SemanticNodeError("Commander history entry requires the complete loyalty counter instruction")
        if amount_spec.value_source is DynamicEntryCounterValueSource.CONTROLLER_LIFE_TOTAL and (
            not complete or descriptor["counter_name"] != "charge" or descriptor["rule_id"] != "614.1c"
        ):
            raise SemanticNodeError("Life-total entry counters require the exact complete charge counter instruction")
        if amount_spec.value_source in ENTRY_CREATURE_VALUE_SOURCES and (
            not complete or descriptor["counter_name"] != "+1/+1" or descriptor["rule_id"] != "614.1c"
        ):
            raise SemanticNodeError("Entry creature values require the exact complete +1/+1 instruction")
        if amount_spec.value_source is DynamicEntryCounterValueSource.MAX_EXILED_CARD_MANA_VALUE and (
            not complete or descriptor["counter_name"] != "+1/+1" or descriptor["rule_id"] != "614.1c"
        ):
            raise SemanticNodeError("Exile mana value requires the exact complete +1/+1 entry instruction")
        if amount_spec.value_source is DynamicEntryCounterValueSource.CAST_BY_ENTRY_CONTROLLER and (
            not complete or descriptor["counter_name"] != "revival" or descriptor["rule_id"] != "614.1c"
            or amount_spec != DynamicEntryCounterAmountSpec(
                DynamicEntryCounterValueSource.CAST_BY_ENTRY_CONTROLLER,
                DynamicEntryCounterCalculation.FIXED_IF_AT_LEAST, coefficient=8, minimum=1,
            )
        ):
            raise SemanticNodeError("Cast entry requires the complete eight-revival-counter contract")
        maximum_counter = PUBLIC_MAXIMUM_ENTRY_COUNTER_NAMES.get(amount_spec.value_source)
        if maximum_counter is not None and (
            not complete or descriptor["counter_name"] != maximum_counter or descriptor["rule_id"] != "614.1c"
        ):
            raise SemanticNodeError("Maximum entry counts require the exact complete counter instruction")
        return DynamicSelfEntryCounterNode(
            counter_name=descriptor["counter_name"],
            amount_spec=amount_spec,
            rule_id=descriptor["rule_id"],
        )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: ZoneChangeReplacementContext,
    ) -> tuple[ZoneDestinationIntent, ...]:
        self.validate(descriptor)
        return ()

    def subject_replacement_effect(
        self,
        descriptor: Mapping[str, Any],
        *,
        subject: ZoneChangeSubjectSnapshot,
        component_id: str,
    ) -> ReplacementEffect | None:
        node = self.validate(descriptor)
        if subject.destination_controller is None:
            raise SemanticNodeError(
                "Dynamic self-entry counters require a destination controller"
            )
        if not component_id:
            raise SemanticNodeError(
                "Dynamic self-entry counters require stable component identity"
            )
        amount = subject.self_entry_counter_amounts.get(component_id)
        if type(amount) is not int or amount < 0:
            raise SemanticNodeError(
                "Dynamic self-entry counter amount is missing from its snapshot"
            )
        if amount == 0:
            return None
        return ReplacementEffect(
            effect_id=f"{self.handler_id}:{subject.object_ref}:{component_id}",
            source_id=subject.object_ref,
            event_kind=self.event,
            replacement_class=ReplacementClass.OTHER,
            conditions={
                "destination": {"eq": "battlefield"},
                "object_ref": {"eq": subject.object_ref},
            },
            operations=(
                CreateAffectedObjectCounter(
                    counter_name=node.counter_name,
                    amount=amount,
                    placing_player=subject.destination_controller,
                    source_ref=subject.object_ref,
                    sequence=0,
                ),
            ),
            optional=False,
            label=(
                f"{subject.object_ref}: enter with {amount} "
                f"{node.counter_name} counter(s)"
            ),
        )


def program_static_component_is_applicable(
    host: Any,
    program: Any,
    card: Any,
    *,
    prospective_zone: str | None = None,
    prospective_controller: str | None = None,
) -> bool:
    """Apply the shared layer-6 component-presence result when required."""

    return (
        CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
        or program.key
        in host._effective_static_component_keys(
            card,
            prospective_zone=prospective_zone,
            prospective_controller=prospective_controller,
        )
    )


def dynamic_self_entry_counter_amounts_from_programs(
    host: Any,
    *,
    programs: Sequence[Any],
    record: Any,
    card: Any,
    destination: str,
    destination_controller: str | None,
    prospective_name: str,
    mana_colors_spent: Sequence[str],
) -> Mapping[str, int]:
    """Freeze component-keyed amounts from applicable typed programs."""

    if destination != "battlefield" or destination_controller is None:
        return {}
    handler = DynamicSelfEntryCounterHandler()
    amounts: dict[str, int] = {}
    for program in programs:
        if not program_matches_face(
            record,
            program,
            card,
            prospective_name=prospective_name or None,
        ) or not program_static_component_is_applicable(
            host,
            program,
            prospective_face_view(record, card, prospective_name),
            prospective_zone=destination,
            prospective_controller=destination_controller,
        ):
            continue
        for descriptor_index, descriptor in enumerate(program.handlers):
            if (
                descriptor.get("handler_id")
                != DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID
            ):
                continue
            node = handler.validate(descriptor)
            component_id = f"{program.key}:{descriptor_index}"
            amounts[component_id] = dynamic_entry_counter_amount(
                host,
                card=card,
                destination_controller=destination_controller,
                amount_spec=node.amount_spec,
                mana_colors_spent=mana_colors_spent,
            )
    return dict(sorted(amounts.items()))


def _trusted_dynamic_entry_programs(host: Any, record: Any) -> tuple[Any, ...]:
    return tuple(
        program
        for program in host.semantics.runtime_handler_programs_for_oracle(
            record.oracle_id,
            active_zone="all",
            event="zone.change",
        )
        if host.semantic_program_is_current_trusted(program)
    )


def dynamic_self_entry_counter_amounts(
    host: Any,
    *,
    card: Any,
    destination: str,
    destination_controller: str | None,
    mana_colors_spent: Sequence[str],
    prospective_name: str | None = None,
) -> Mapping[str, int]:
    """Freeze one entering card's typed dynamic counter amounts."""

    record = host.card_record(card)
    if record is None:
        return {}
    return dynamic_self_entry_counter_amounts_from_programs(
        host,
        programs=_trusted_dynamic_entry_programs(host, record),
        record=record,
        card=card,
        destination=destination,
        destination_controller=destination_controller,
        prospective_name=prospective_name if prospective_name is not None else str(card.active_face or ""),
        mana_colors_spent=mana_colors_spent,
    )


def subject_dynamic_self_entry_amounts(
    host: Any,
    *,
    record: Any | None,
    card: Any,
    destination: str,
    destination_controller: str | None,
    prospective_name: str,
    supplied_amounts: Mapping[str, Mapping[str, int]],
    mana_colors_spent: Mapping[str, Sequence[str]],
) -> Mapping[str, int]:
    if card.object_id in supplied_amounts:
        return supplied_amounts[card.object_id]
    if record is None:
        return {}
    return dynamic_self_entry_counter_amounts_from_programs(
        host,
        programs=_trusted_dynamic_entry_programs(host, record),
        record=record,
        card=card,
        destination=destination,
        destination_controller=destination_controller,
        prospective_name=prospective_name,
        mana_colors_spent=tuple(mana_colors_spent.get(card.object_id, ())),
    )


def intrinsic_entry_counter_handlers():
    return (
        DynamicSelfEntryCounterHandler(), EntryCounterTransferHandler(), ChosenEntryCounterTransferHandler(),
        SelfEntryCounterHandler(), SelfTappedCounterEntryHandler(),
    )


__all__ = [
    "DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID",
    "DynamicSelfEntryCounterHandler",
    "DynamicSelfEntryCounterNode",
    "dynamic_self_entry_counter_amounts",
    "dynamic_self_entry_counter_amounts_from_programs",
    "program_static_component_is_applicable",
    "SELF_ENTRY_COUNTER_HANDLER_ID",
    "SelfEntryCounterHandler",
    "SelfEntryCounterNode",
    "subject_dynamic_self_entry_amounts",
]
