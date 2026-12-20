from __future__ import annotations

from dataclasses import dataclass, replace
from functools import lru_cache
import re
from typing import Any, Mapping, Protocol, Sequence

from ..card_program_faces import program_matches_face, selected_face_id, prospective_face_view
from ..characteristic_read_frames import characteristic_read_method
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..commander_zones import (
    capture_composed_commander_zone_components,
    CommanderZoneError,
)
from ..composition_replacements import capture_composed_card_zone_components
from ..entry_counters import (
    EntryCounterError,
    EffectEntryCounter,
    IntrinsicEntryCounter,
    effect_entry_counter_effects,
    intrinsic_entry_counter_effects,
)
from ..entry_keyword_grants import (
    EntryKeywordGrant,
)
from ..entry_state_metrics import controller_basic_land_types
from ..replacement_effects import (
    AffectedObject,
    CreateAffectedObjectCounter,
    ReplaceableEvent,
    ReplacementBatchChoice,
    ReplacementClass,
    ReplacementEffect,
    ReplacementEventBatch,
    ReplacementSelection,
    ReplacementChoiceRequired,
    advance_replacement_batch,
    replacement_choice,
)
from ..rules.capabilities import load_default_capability_registry
from ..turn_history import opponent_damage_total_this_turn
from ..flashback import flashed_back_subject_replacements
from ..harmonize import harmonize_subject_replacements
from ..cast_lifecycles import fixed_cast_lifecycle_subject_replacements
from ..unearth import unearthed_leave_replacement
from ..rules.finality_counters import finality_counter_replacement
from ..rules.damage_death_exile import damage_death_exile_replacements
from ..rules.reanimation_followup import linked_departure_exile_replacements
from ..zone_trigger_events import ZoneTransitionKind
from .component_registry import RuntimeComponentRegistry, exact_fields, validate_handler_envelope
from .context import SemanticNodeError
from .counter_replacements import (
    collect_counter_placement_replacement_effects,
)
from .self_entry_counters import (
    intrinsic_entry_counter_handlers,
    program_static_component_is_applicable,
    subject_dynamic_self_entry_amounts,
)
from .conditional_entry_counters import ConditionalSelfEntryCounterHandler
from .sunburst import SunburstEntryCounterHandler
from .entry_choices import ReadAheadEntryChoiceHandler, RiotEntryChoiceHandler, KeywordCounterEntryChoiceHandler
from .tribute import TributeEntryHandler
from .entry_designations import (
    CountedCreatureTypeEntryDesignationHandler, EntryCardNameHandler, EntryDesignationHandler,
    EntryNumberDesignationHandler, LimitedCreatureTypeEntryDesignationHandler, LinkedCardTypeEntryHandler,
    LinkedProtectionCardTypeEntryHandler,
    CountedEntryOpponentHandler, EntryOpponentDesignationHandler, EntryPairDesignationHandler, EntryPlayerDesignationHandler,
    EntryControlOpponentHandler, SelfChosenSubtypeEntryHandler,
)
from .entry_control_opponent import prepare_controlled_entry_batch
from .entry_color_exclusion import ExcludedColorEntryDesignationHandler
from .entry_copy import EntryCopyHandler, entry_copy_handler, entry_copy_replacement_effects
from .entry_reveal import EntryRevealHandler,entry_reveal_replacement_effects
from .day_night_entry import DayNightEntryHandler
from .linked_loyalty_emblem_entry import LinkedLoyaltyEmblemEntryHandler
from .entry_land_discard import EntryLandDiscardHandler, entry_land_discard_effects
from .linked_graveyard_entry import LINKED_GRAVEYARD_ENTRY_HANDLERS
from ..rules.amplify import AMPLIFY_HANDLER
from .amplify import AmplifyEntryHandler, amplify_replacement_effects
from .devour import DevourEntryHandler,devour_replacement_effects,capture_devour_candidates
from .preparation import PreparationEntryHandler
from .kicker import FixedKickedEntryHandler
from .multikicker import MultikickerEntryHandler, prospective_multikicker_fields
from .madness import MadnessDiscardReplacementHandler
from .opponent_discard_entry import OpponentDiscardEntryHandler
from ..discard_effect_origin import DiscardEffectOrigin
from .self_graveyard_exile import (
    SELF_GRAVEYARD_REPLACEMENT_HANDLERS, SelfDeathLibraryHandler, SelfGraveyardExileHandler,
    SelfGraveyardShuffleHandler, prepare_commander_zone_replacements,
)
from ..rules.effect_discard_library_top import (
    EFFECT_DISCARD_LIBRARY_TOP_CAPABILITY,
    EFFECT_DISCARD_LIBRARY_TOP_HANDLER,
    EffectDiscardLibraryTopHandler,
    collect_effect_discard_library_top_effects,
)
from ..rules.noncast_creature_entry_exile import (
    NONCAST_CREATURE_ENTRY_EXILE_CAPABILITY,
    NONCAST_CREATURE_ENTRY_EXILE_HANDLER,
    NoncastCreatureEntryExileHandler,
    collect_noncast_creature_entry_exile_effects,
)
from ..rules.entry_basic_land_sacrifice import (
    ENTRY_LAND_SACRIFICE_CAPABILITY,
    ENTRY_LAND_SACRIFICE_HANDLER,
    EntryBasicLandSacrificeHandler,
    collect_entry_basic_land_sacrifice_effects,
)
from ..rules.turn_controlled_graveyard_exile_return import (
    collect_turn_controlled_graveyard_exile_return_effects,
)
from ..read_ahead import read_ahead_entry_handler_descriptor
from .entry_state import (
    ENTRY_STATE_HANDLER_ID,
    EntryRadChoiceHandler,
    EntryStateReplacementHandler,
    FixedEntryConditionReplacementHandler,
)
from .external_entry_state import ExternalEntryStateHandler
from .external_entry_counters import (
    ExternalChosenSubtypeEntryCounterHandler, ExternalDeathCountEntryCounterHandler,
    ExternalEntryCounterHandler, ExternalNontokenEntryCounterHandler, ExternalSubtypeCountEntryCounterHandler,
)
from .qualified_entry_state import QualifiedEntryStateHandler
from .zone_replacement_model import (
    PreparedZoneChange,
    SUPPORTED_ZONE_DESTINATIONS,
    ZoneChangeReplacementContext,
    ZoneChangeReplacementResolution,
    ZoneChangeReplacementSnapshot,
    ZoneChangeSubjectSnapshot,
    ZoneDestinationIntent,
    ZoneDestinationReplacementNode,
    ZoneReplacementError,
)
from .zone_replacement_inputs import (
    intrinsic_saga_aware_entry_preview,
    fixed_entry_condition_metrics,
    intrinsic_subject_replacement_effects,
    source_local_zone_replacement_effects, source_zone_replacement_context,
    active_zone_replacement_sources,
    subject_entry_counter_fields,
    zone_change_subject_characteristics,
    validated_zone_change_snapshot_inputs,
    zone_change_snapshot_events,
    zone_change_subject_card,
)


from .graveyard_exile import GraveyardExileReplacementHandler, GraveyardExileTokenTriggerHandler
from .linked_graveyard_exile import LinkedDeathExileLifeHandler, LinkedGraveyardExileReplacementHandler
from ..rules.zone_replacement_publication import log_applied_zone_replacements


_DESTINATION_HANDLER_ID = "replacement.zone.destination.v1"
_COUNTERS_FIELD = "counters"


class ZoneReplacementHost(Protocol):
    state: Any
    semantics: Any
    card_db: Any

    @property
    def active_seats(self) -> list[str]: ...

    def _semantic_event_sources(
        self, *, zones: set[str]
    ) -> Sequence[Any]: ...

    def semantic_program_is_current_trusted(self, program: Any) -> bool: ...

    def apnap_order(self, *, start: str | None = None) -> list[str]: ...

    def _effective_card_data(self, card: Any) -> Mapping[str, Any]: ...

    def _effective_static_component_keys(
        self,
        card: Any,
        *,
        prospective_zone: str | None = None,
        prospective_controller: str | None = None,
    ) -> tuple[str, ...]: ...

    def card_record(self, card: Any) -> Any: ...

    def _type_parts(
        self, type_line: str
    ) -> tuple[set[str], set[str], set[str]]: ...

    def _log(
        self,
        actor: str | None,
        code: str,
        message: str,
        details: Mapping[str, Any] | None = None,
        *,
        importance: int = 1,
        changed_objects: Sequence[str] | None = None,
        visibility: Sequence[str] | None = None,
    ) -> Any: ...


@dataclass(frozen=True, slots=True)
class ZoneDestinationReplacementHandler:
    handler_id: str = _DESTINATION_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.zone.destination"
    event: str = "zone.change"
    rule_references: tuple[str, ...] = (
        "400.6",
        "614.1",
        "614.1a",
        "614.5",
        "616.1",
        "616.1f",
        "616.2",
    )
    capability_dependencies: tuple[str, ...] = (
        "zone.change.destination_replacement",
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> ZoneDestinationReplacementNode:
        validate_handler_envelope(self, descriptor, {"condition", "destination", _COUNTERS_FIELD})
        condition = descriptor["condition"]
        if not isinstance(condition, Mapping):
            raise SemanticNodeError("runtime handler condition must be an object")
        exact_fields(
            condition,
            {"destination", "object_kind", "owner_relation"},
            field="runtime handler condition",
        )
        destination = str(condition["destination"] or "")
        object_kind = str(condition["object_kind"] or "")
        owner_relation = str(condition["owner_relation"] or "")
        replacement_destination = str(descriptor["destination"] or "")
        if (
            destination not in SUPPORTED_ZONE_DESTINATIONS
            or replacement_destination not in SUPPORTED_ZONE_DESTINATIONS
        ):
            raise SemanticNodeError(
                "Zone destination replacement requires supported game zones"
            )
        if object_kind != "card":
            raise SemanticNodeError(
                "Zone destination replacement currently requires object_kind=card"
            )
        if owner_relation != "opponent":
            raise SemanticNodeError(
                "Zone destination replacement currently requires "
                "owner_relation=opponent"
            )
        counters_value = descriptor[_COUNTERS_FIELD]
        if not isinstance(counters_value, Mapping):
            raise SemanticNodeError("replacement counters must be an object")
        counters: list[tuple[str, int]] = []
        for raw_name, raw_amount in counters_value.items():
            name = " ".join(str(raw_name).casefold().split())
            if (
                not name
                or type(raw_amount) is not int
                or int(raw_amount) < 1
            ):
                raise SemanticNodeError(
                    "replacement counters require positive integer amounts"
                )
            counters.append((name, int(raw_amount)))
        return ZoneDestinationReplacementNode(
            destination=destination,
            object_kind=object_kind,
            owner_relation=owner_relation,
            replacement_destination=replacement_destination,
            counters=tuple(sorted(counters)),
        )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: ZoneChangeReplacementContext,
    ) -> tuple[ZoneDestinationIntent, ...]:
        node = self.validate(descriptor)
        if (
            context.destination != node.destination
            or not context.is_card_object
            or context.object_owner == context.source_controller
        ):
            return ()
        return (
            ZoneDestinationIntent(
                handler_id=self.handler_id,
                source_ref=context.source_ref,
                destination=node.replacement_destination,
                counters=node.counters,
            ),
        )

    def replacement_effect(
        self,
        descriptor: Mapping[str, Any],
        context: ZoneChangeReplacementContext,
    ) -> ReplacementEffect:
        node = self.validate(descriptor)
        return self._source_replacement_effect(
            node,
            source_ref=context.source_ref,
            source_controller=context.source_controller,
            component_id=(
                context.component_id or node.replacement_destination
            ),
        )

    def source_replacement_effect(
        self,
        descriptor: Mapping[str, Any],
        *,
        source_ref: str,
        source_controller: str,
        component_id: str,
    ) -> ReplacementEffect:
        return self._source_replacement_effect(
            self.validate(descriptor),
            source_ref=source_ref,
            source_controller=source_controller,
            component_id=component_id,
        )

    def _source_replacement_effect(
        self,
        node: ZoneDestinationReplacementNode,
        *,
        source_ref: str,
        source_controller: str,
        component_id: str,
    ) -> ReplacementEffect:
        if not source_ref or not source_controller or not component_id:
            raise SemanticNodeError(
                "Zone replacement sources require stable identity"
            )
        operations: list[Mapping[str, Any]] = [
            {
                "op": "set",
                "field": "destination",
                "value": node.replacement_destination,
            }
        ]
        for index, (name, amount) in enumerate(node.counters):
            operations.append(
                CreateAffectedObjectCounter(
                    counter_name=name,
                    amount=amount,
                    placing_player=source_controller,
                    source_ref=source_ref,
                    sequence=index,
                )
            )
        return ReplacementEffect(
            effect_id=(
                f"{self.handler_id}:{source_ref}:{component_id}"
            ),
            source_id=source_ref,
            event_kind=self.event,
            replacement_class=ReplacementClass.OTHER,
            conditions={
                "destination": {"eq": node.destination},
                "object_kind": {"eq": node.object_kind},
                "owner": {"not_in": [source_controller]},
            },
            operations=tuple(operations),
            label=(
                f"{source_ref}: put the card into "
                f"{node.replacement_destination} instead"
            ),
        )


class ZoneChangeReplacementRegistry(
    RuntimeComponentRegistry[
        ZoneChangeReplacementContext,
        ZoneDestinationIntent,
    ]
):
    def replacement_effect(
        self,
        descriptor: Mapping[str, Any],
        context: ZoneChangeReplacementContext,
    ) -> ReplacementEffect:
        return self._compile_replacement_effect(descriptor, context)

    def source_replacement_effect(
        self,
        descriptor: Mapping[str, Any],
        *,
        source_ref: str,
        source_controller: str,
        component_id: str,
        source_context: Any = None,
    ) -> ReplacementEffect | None:
        handler = self._handler(descriptor)
        compiler = getattr(handler, "source_replacement_effect", None)
        if compiler is None:
            raise SemanticNodeError(
                f"Runtime handler {handler.handler_id} cannot compile a "
                "source replacement effect"
            )
        return compiler(
            descriptor,
            source_ref=source_ref,
            source_controller=source_controller,
            component_id=component_id,
            **({'source_context':source_context} if source_context is not None else {}),
        )

    def source_replacement_effects(self, descriptor, *, source_ref, source_controller,
                                   component_id, source_context=None) -> tuple[ReplacementEffect, ...]:
        handler = self._handler(descriptor)
        compiler = getattr(handler, 'source_replacement_effects', None)
        if compiler is not None:
            effects = tuple(compiler(descriptor, source_ref=source_ref,
                source_controller=source_controller, component_id=component_id,
                source_context=source_context))
            if any(not isinstance(effect, ReplacementEffect) for effect in effects):
                raise SemanticNodeError('Source replacement compilation must be typed')
            return effects
        effect = self.source_replacement_effect(descriptor, source_ref=source_ref,
            source_controller=source_controller, component_id=component_id, source_context=source_context)
        return () if effect is None else (effect,)

    def subject_replacement_effect(
        self,
        descriptor: Mapping[str, Any],
        *,
        subject: ZoneChangeSubjectSnapshot,
        component_id: str,
    ) -> ReplacementEffect | None:
        handler = self._handler(descriptor)
        compiler = getattr(handler, "subject_replacement_effect", None)
        if compiler is None:
            raise SemanticNodeError(
                f"Runtime handler {handler.handler_id} cannot compile an "
                "affected-object replacement effect"
            )
        return compiler(
            descriptor,
            subject=subject,
            component_id=component_id,
        )

    def subject_replacement_effects(
        self,
        descriptor: Mapping[str, Any],
        *,
        subject: ZoneChangeSubjectSnapshot,
        component_id: str,
        host: ZoneReplacementHost | None = None,
        simultaneous_departures: tuple[str, ...] = (),
    ) -> tuple[ReplacementEffect, ...]:
        return intrinsic_subject_replacement_effects(
            self._handler(descriptor), descriptor, subject=subject, component_id=component_id,
            host=host, simultaneous_departures=simultaneous_departures, fallback=self.subject_replacement_effect,
        )


@lru_cache(maxsize=1)
def default_zone_change_replacement_registry(
) -> ZoneChangeReplacementRegistry:
    from .chosen_basic_land_entry import ChosenBasicLandEntryHandler
    from .conditional_entry_counters import VariableBloodthirstHandler

    capabilities = load_default_capability_registry()
    variable = VariableBloodthirstHandler()
    # Registry membership requires a verified closure. Dispatch still
    # requires a current trusted program for the game's own profile.
    enable_x = bool(variable.capability_dependencies) and any(
        capabilities.closure(variable.capability_dependencies, profile=profile).trusted
        for profile in capabilities.profiles
    )
    registry = ZoneChangeReplacementRegistry(
        (
            ConditionalSelfEntryCounterHandler(),
            *((variable,) if enable_x else ()),
            EntryStateReplacementHandler(),
            EntryRadChoiceHandler(),
            ExternalEntryStateHandler(),
            QualifiedEntryStateHandler(),
            ExternalEntryCounterHandler(),
            ExternalChosenSubtypeEntryCounterHandler(),
            ExternalNontokenEntryCounterHandler(),
            ExternalDeathCountEntryCounterHandler(),
            ExternalSubtypeCountEntryCounterHandler(),
            FixedEntryConditionReplacementHandler(),
            EntryDesignationHandler(),
            EntryNumberDesignationHandler(),
            LinkedCardTypeEntryHandler(),
            LinkedProtectionCardTypeEntryHandler(),
            EntryCardNameHandler(),
            EntryOpponentDesignationHandler(),
            EntryPlayerDesignationHandler(),
            EntryPairDesignationHandler(),
            EntryControlOpponentHandler(),
            CountedEntryOpponentHandler(),
            ExcludedColorEntryDesignationHandler(),
            LimitedCreatureTypeEntryDesignationHandler(),
            CountedCreatureTypeEntryDesignationHandler(),
            SelfChosenSubtypeEntryHandler(),
            ChosenBasicLandEntryHandler(),
            EntryCopyHandler(),
            entry_copy_handler(2),
            entry_copy_handler(3),
            entry_copy_handler(4),
            entry_copy_handler(5),
            entry_copy_handler(6),
            entry_copy_handler(7),
            entry_copy_handler(8),
            entry_copy_handler(9),
            entry_copy_handler(10),
            entry_copy_handler(11),
            entry_copy_handler(12),
            entry_copy_handler(13),
            entry_copy_handler(14),
            entry_copy_handler(15),
            entry_copy_handler(16),
            *LINKED_GRAVEYARD_ENTRY_HANDLERS,
            EntryRevealHandler(),
            DayNightEntryHandler(),
            LinkedLoyaltyEmblemEntryHandler(),
            EntryLandDiscardHandler(),
            AmplifyEntryHandler(),
            DevourEntryHandler(),
            PreparationEntryHandler(),
            ReadAheadEntryChoiceHandler(),
            RiotEntryChoiceHandler(),
            TributeEntryHandler(),
            KeywordCounterEntryChoiceHandler(),
            FixedKickedEntryHandler(),
            MultikickerEntryHandler(),
            MadnessDiscardReplacementHandler(),
            OpponentDiscardEntryHandler(),
            SelfGraveyardExileHandler(),
            SelfGraveyardShuffleHandler(),
            SelfDeathLibraryHandler(),
            *(
                (EffectDiscardLibraryTopHandler(),)
                if capabilities.capability(EFFECT_DISCARD_LIBRARY_TOP_CAPABILITY) is not None
                else ()
            ),
            *(
                (NoncastCreatureEntryExileHandler(),)
                if capabilities.capability(NONCAST_CREATURE_ENTRY_EXILE_CAPABILITY) is not None
                else ()
            ),
            *(
                (EntryBasicLandSacrificeHandler(),)
                if capabilities.capability(ENTRY_LAND_SACRIFICE_CAPABILITY) is not None
                else ()
            ),
            *intrinsic_entry_counter_handlers(),
            SunburstEntryCounterHandler(),
            ZoneDestinationReplacementHandler(),
            GraveyardExileReplacementHandler(),
            LinkedGraveyardExileReplacementHandler(),
            LinkedDeathExileLifeHandler(),
            GraveyardExileTokenTriggerHandler(),
        )
    )
    return registry.freeze_with_capabilities(capabilities)


def _zone_change_programs_for_record(
    host: ZoneReplacementHost,
    record: Any,
    *,
    active_zone: str,
) -> tuple[Any, ...]:
    """Return trusted programs plus the narrow historical-v3 entry adapter.

    A current registry must contain its compiler output and never reaches the
    adapter.  Historical Game Record v3 snapshots did not serialize the new
    entry-state handler, so replay may compile only that exact handler family
    from the record's pinned card database when the snapshot compatibility bit
    is enabled.
    """

    programs = tuple(
        program
        for program in host.semantics.runtime_handler_programs_for_oracle(
            record.oracle_id,
            active_zone=active_zone,
            event="zone.change",
        )
        if host.semantic_program_is_current_trusted(program)
    )
    if any(
        descriptor.get("handler_id") == ENTRY_STATE_HANDLER_ID
        for program in programs
        for descriptor in program.handlers
    ):
        return programs
    if not host.semantics.runtime_handler_compatibility_enabled:
        return programs

    # This import is intentionally operation-local.  It is a replay adapter,
    # not a second runtime Oracle interpretation path for current games.
    from ..oracle_ir import generated_programs

    try:
        generated = generated_programs(
            host.card_db,
            record,
            trust_level="trusted",
            capability_registry=load_default_capability_registry(),
        )
    except ValueError:
        return programs
    entry_programs = tuple(
        replace(program, coverage=[value for value in program.coverage
            if value != CURRENT_ABILITY_FRAGMENT_COVERAGE])
        for program in generated
        if program.active_zone == active_zone
        and program.event == "zone.change"
        and any(
            descriptor.get("handler_id") == ENTRY_STATE_HANDLER_ID
            for descriptor in program.handlers
        )
    )
    # Historical v3 registries have no indexed current-component fragment for
    # this replay-only adapter. Preserve their pre-fragment entry contract.
    return (*programs, *entry_programs)


def collect_zone_change_replacement_effects(
    host: ZoneReplacementHost,
    *,
    sources: Sequence[Any] | None = None,
    source_zones: Mapping[str, str] | None = None,
) -> tuple[ReplacementEffect, ...]:
    """Compile trusted ambient zone replacements without card dispatch.

    The returned effects contain only source semantics.  Affected-object facts
    are bound later by the immutable event snapshot, so one effect can safely
    participate in every event of a simultaneous batch.
    """

    candidates = (
        list(sources)
        if sources is not None
        else host._semantic_event_sources(zones={"battlefield"})
    )
    registry = default_zone_change_replacement_registry()
    effects = list(damage_death_exile_replacements(host.state))
    effects.extend(linked_departure_exile_replacements(host.state))
    if any(
        "p2_b2_36_eighth_doctor_ltb_exile" in p.stats
        for p in host.state.players.values()
    ) or any(
        "p2_b2_36_eighth_doctor_ltb_exile" in c.annotations
        for c in host.state.cards.values()
    ):
        from .p2_static_control_07_runtime import eighth_doctor_ltb_exile_replacements

        effects.extend(eighth_doctor_ltb_exile_replacements(host.state))
    if host.state.continuous_effects:
        from ..rules.shared_type_return import granted_departures

        effects.extend(granted_departures(host))
    unearth_version = getattr(host.state, "unearth_leave_replacement_version", None)
    for source in candidates:
        active_zone = (
            source_zones.get(source.object_id, source.zone)
            if source_zones is not None
            else source.zone
        )
        if (
            active_zone != "battlefield"
            or source.phased_out
            or source.controller not in host.active_seats
        ):
            continue
        for replacement in (unearthed_leave_replacement(source, version=unearth_version),
                            finality_counter_replacement(source)):
            if replacement is not None:effects.append(replacement)
        record = host.card_record(source)
        if record is None:
            continue
        programs = _zone_change_programs_for_record(
            host,
            record,
            active_zone="battlefield",
        )
        for program in programs:
            if (not program_matches_face(record, program, source)
                    or not program_static_component_is_applicable(host,program,source)):
                continue
            for descriptor_index, descriptor in enumerate(program.handlers):
                if descriptor.get('handler_id') in (
                    *SELF_GRAVEYARD_REPLACEMENT_HANDLERS,
                    EFFECT_DISCARD_LIBRARY_TOP_HANDLER,
                    NONCAST_CREATURE_ENTRY_EXILE_HANDLER,
                    ENTRY_LAND_SACRIFICE_HANDLER,
                ):
                    continue
                effects.extend(registry.source_replacement_effects(
                        descriptor,
                        source_ref=source.ref,
                        source_controller=source.controller,
                        component_id=f"{program.key}:{descriptor_index}",
                        source_context=source_zone_replacement_context(host, source, descriptor),
                    ))
    effects.extend(
        collect_counter_placement_replacement_effects(
            host,
            sources=candidates,
            source_zones=source_zones,
        )
    )
    return tuple(effects)


def typed_entry_life_payment_amount(
    host: ZoneReplacementHost,
    record: Any,
    *,
    card: Any | None = None,
    prospective_name: str | None = None,
) -> int:
    """Return the source-pinned optional entry payment for one exact face."""

    handler = EntryStateReplacementHandler()
    amounts: list[int] = []
    programs = _zone_change_programs_for_record(
        host,
        record,
        active_zone="all",
    )
    for program in programs:
        if not program_matches_face(
            record,
            program,
            card,
            prospective_name=prospective_name,
        ):
            continue
        for descriptor in program.handlers:
            if descriptor.get("handler_id") != ENTRY_STATE_HANDLER_ID:
                continue
            amount = handler.optional_life_amount(descriptor)
            if amount:
                amounts.append(amount)
    if len(amounts) > 1:
        raise SemanticNodeError(
            "One selected face cannot authorize multiple entry life payments"
        )
    return amounts[0] if amounts else 0


@characteristic_read_method
def _zone_change_snapshot_subjects(
    host: ZoneReplacementHost,
    changes: Sequence[tuple[str, str]],
    *,
    destination_controllers: Mapping[str, str | None],
    entry_characteristics: Mapping[str, Mapping[str, Any]],
    effect_entry_counters: Mapping[str, Sequence[EffectEntryCounter]],
    self_entry_counter_amounts: Mapping[str, Mapping[str, int]],
    mana_colors_spent: Mapping[str, Sequence[str]],
    requested_tapped: Mapping[str, bool],
    entry_pay_life: Mapping[str, bool | None],
    transition_kinds: Mapping[str, ZoneTransitionKind],
    error_type: type[Exception],
    prospective_objects: Mapping[str, Any],
    discard_effect_origin: DiscardEffectOrigin | None = None,
) -> tuple[ZoneChangeSubjectSnapshot, ...]:
    subjects: list[ZoneChangeSubjectSnapshot] = []
    entry_metrics_by_controller: dict[str | None, Mapping[str, int]] = {}
    for object_id, destination in changes:
        card = zone_change_subject_card(host, object_id, prospective_objects, error_type)
        try:
            characteristics, destination_controller, card_types, subtypes, supertypes = zone_change_subject_characteristics(
                host, card, destination, entry_characteristics, destination_controllers)
            counters = tuple(effect_entry_counters.get(card.object_id, ()))
            controlled_basic_types = controller_basic_land_types(
                host,
                destination_controller,
            )
            record = host.card_record(card)
            prospective_name = str(characteristics.get("name") or "")
            intrinsic_counters, granted_chapters = intrinsic_saga_aware_entry_preview(
                host, card, record, destination, destination_controller, characteristics,
                card_types, subtypes, _zone_change_programs_for_record,
            )
            if destination == "battlefield" and card.zone == "stack":
                intrinsic_counters, counters = _compleated_counters(
                    card, characteristics, intrinsic_counters, counters, card_types,
                )
            subjects.append(
                ZoneChangeSubjectSnapshot(
                    active_players=tuple(host.active_seats),
                    object_id=card.object_id,
                    prospective_subject=card.object_id in prospective_objects and card.object_id not in host.state.cards,
                    object_ref=card.ref,
                    logical_object_id=card.logical_object_id,
                    owner=card.owner,
                    controller=(
                        card.controller
                        if card.zone in {"battlefield", "stack"}
                        else None
                    ),
                    origin=card.zone,
                    destination=destination,
                    destination_controller=destination_controller,
                    entry_face_id=(
                        selected_face_id(
                            record,
                            card,
                            prospective_name=prospective_name or None,
                        )
                        if record is not None
                        else "front"
                    ),
                    opponent_damage_total_this_turn=(
                        opponent_damage_total_this_turn(
                            host.state.turn_history,
                            turn_sequence=host.state.turn_sequence,
                            player=destination_controller,
                            active_players=host.active_seats,
                        )
                        if destination_controller is not None
                        else 0
                    ),
                    mana_colors_spent=tuple(
                        mana_colors_spent.get(card.object_id, ())
                    ),
                    intrinsic_entry_counters=intrinsic_counters,
                    granted_read_ahead_chapters=granted_chapters,
                    effect_entry_counters=counters,
                    self_entry_counter_amounts=subject_dynamic_self_entry_amounts(
                        host,
                        card=card,
                        record=record,
                        destination=destination,
                        destination_controller=destination_controller,
                        prospective_name=prospective_name,
                        supplied_amounts=self_entry_counter_amounts,
                        mana_colors_spent=mana_colors_spent,
                    ),
                    requested_tapped=bool(
                        requested_tapped.get(card.object_id, False)
                    ),
                    entry_pay_life=entry_pay_life.get(card.object_id, False),
                    opponent_count=(
                        sum(
                            1
                            for seat in host.active_seats
                            if seat != destination_controller
                        )
                        if destination_controller is not None
                        else 0
                    ),
                    controller_basic_land_types=controlled_basic_types,
                    entry_condition_metrics=fixed_entry_condition_metrics(
                        host,
                        record=record,
                        card=card,
                        programs=(_zone_change_programs_for_record(host, record, active_zone="all")
                                  if destination == "battlefield" and record is not None else ()),
                        destination_controller=destination_controller,
                        prospective_name=prospective_name,
                        cache=entry_metrics_by_controller,
                    ),
                    **subject_entry_counter_fields(host, card, destination, destination_controller,
                        characteristics, (card_types, subtypes, supertypes), counters),
                    is_card_object=card.is_card_object,
                    discard_effect_origin=(
                        discard_effect_origin if card.zone == "hand" and destination == "graveyard"
                        and transition_kinds.get(card.object_id) is ZoneTransitionKind.DISCARD else None
                    ),
                    transition_kind=transition_kinds.get(
                        card.object_id,
                        ZoneTransitionKind.ORDINARY,
                    ),
                    is_commander=bool(card.is_commander),
                    commander_designation_id=card.commander_designation_id,
                    commander_components=capture_composed_commander_zone_components(card),
                    card_components=capture_composed_card_zone_components(card),
                    **prospective_multikicker_fields(host, card, destination),
                )
            )
        except (
            EntryCounterError,
            SemanticNodeError,
            ZoneReplacementError,
        ) as exc:
            raise error_type(str(exc)) from exc
    return tuple(subjects)


def _compleated_entry(card, characteristics, counters):
    return _compleated_counters(card, characteristics, counters, (), ())[0]


def _compleated_counters(card, characteristics, counters, effects, card_types):
    """Spend one reduction across the proposed entry, preserving counter provenance."""
    key = "compleated_life_symbols"
    if key not in card.annotations or not any(
        str(word).casefold() == "compleated" for word in characteristics.get("keywords") or ()
    ):
        return counters, effects
    fact = card.annotations[key]
    if (not isinstance(fact, Mapping) or set(fact) != {"object", "count"}
            or type(fact["object"]) is not str or not fact["object"].strip()
            or fact["object"] != card.logical_object_id
            or type(fact["count"]) is not int or fact["count"] <= 0):
        raise EntryCounterError("Invalid Compleated cast choices")
    remaining = 2 * fact["count"]

    def reduce_batch(batch, *, intrinsic):
        nonlocal remaining
        for counter in batch:
            required = counter.required_type if intrinsic else counter.required_entry_type
            if (not remaining or counter.counter_name != "loyalty"
                    or (required and card_types and required not in card_types)
                    or (not intrinsic and counter.destination != "battlefield")):
                yield counter
                continue
            removed = min(remaining, counter.amount)
            remaining -= removed
            # Intrinsic zero retains the printed entry rule. Effect amounts must be positive.
            if intrinsic or removed < counter.amount:
                yield replace(counter, amount=counter.amount - removed)

    return tuple(reduce_batch(counters, intrinsic=True)), tuple(reduce_batch(effects, intrinsic=False))


def _printed_designations(effects, *, copy_possible):
    """Keep printed choices off a donor form before the choice is issued."""
    if not copy_possible:
        return effects
    from ..entry_designations import EntryDesignationKind
    from ..replacement.operations import SetField

    fields = {kind.event_field for kind in EntryDesignationKind}
    return tuple(
        replace(effect, conditions={**effect.conditions, "entry_copy_form": {"eq": None}})
        if "entry_copy_form" not in effect.conditions and any(
            isinstance(op, SetField) and op.field in fields for op in effect.operations
        ) else effect
        for effect in effects
    )


def form_intrinsic_entry_effects(
    *,
    object_ref: str,
    destination_controller: str,
    counters: Sequence[IntrinsicEntryCounter],
    copy_possible: bool,
) -> tuple[ReplacementEffect, ...]:
    """Resolve printed seeds only after entry-copy choices (CR 616.1c, 616.1e)."""
    effects = intrinsic_entry_counter_effects(
        object_ref=object_ref, destination_controller=destination_controller, counters=counters,
    )
    if not copy_possible:
        return effects
    result = []
    for effect in effects:
        # Donor binding replaces the initial null guard with its own form.
        # The lowering owner omits zero instructions but keeps each original
        # sequence. Never infer an origin from the amount or counter name.
        operation, = effect.operations
        if counters[operation.sequence].from_printed_value:
            effect = replace(
                effect,
                replacement_class=ReplacementClass.OTHER,
                conditions={**effect.conditions, "entry_copy_form": {"eq": None}},
            )
        result.append(effect)
    return tuple(result)


def granted_chapter_effects(subject, *, copy_possible):
    if not subject.granted_read_ahead_chapters:
        return ()
    effects = ReadAheadEntryChoiceHandler().subject_replacement_effects(
        read_ahead_entry_handler_descriptor(subject.granted_read_ahead_chapters),
        subject=subject, component_id="granted-read-ahead",
    )
    if not copy_possible:
        return effects
    # Copy choices precede the chapter selection, including a second acquired copy.
    return tuple(replace(effect, replacement_class=ReplacementClass.OTHER,
                         conditions={**effect.conditions, "entry_copy_form": {"eq": None}})
                 for effect in effects)


def _zone_change_snapshot_effects(
    host: ZoneReplacementHost,
    subjects: Sequence[ZoneChangeSubjectSnapshot],
    active_sources: Sequence[Any],
    prospective_objects: Mapping[str, Any],
) -> tuple[ReplacementEffect, ...]:
    from ..rules.cast_grant_riders import cast_grant_rider_replacements
    from .riot_grants import granted_riot_entry_effects
    from ..rules.owned_graveyard_turn_play import owned_graveyard_turn_play_replacements

    ambient_effects = collect_zone_change_replacement_effects(
        host,
        sources=active_sources, source_zones={source.object_id: "battlefield" for source in active_sources},
    )
    subject_cards = {**host.state.cards, **prospective_objects}
    simultaneous_departures = tuple(subject.object_id for subject in subjects if subject.destination != "battlefield")
    # Only entrants with a possible copy need the form-aware order. Preserve
    # existing snapshots and ordering for unrelated simultaneous entrants.
    copies = {
        subject.object_id: entry_copy_replacement_effects(
            host, subject, prospective_objects=prospective_objects, simultaneous_departures=simultaneous_departures,
        )
        for subject in subjects
    }
    intrinsic_effects = tuple(
        effect
        for subject in subjects
        if subject.destination_controller is not None
        for effect in form_intrinsic_entry_effects(
            copy_possible=bool(copies[subject.object_id]),
            object_ref=subject.object_ref,
            destination_controller=subject.destination_controller,
            counters=subject.intrinsic_entry_counters,
        )
    )
    generated_effects = tuple(
        effect
        for subject in subjects
        for effect in effect_entry_counter_effects(
            object_ref=subject.object_ref, counters=subject.effect_entry_counters,
        )
    )
    registry = default_zone_change_replacement_registry()
    self_entry_effects: list[ReplacementEffect] = []
    subject_effects: list[ReplacementEffect] = []
    if any(subject.destination == "battlefield" for subject in subjects):
        from ..external_entry_counter_model import (
            EXTERNAL_ENTRY_COUNTER_HANDLER, ExternalEntryCounterSourceSnapshot,
        )

        for source in host._semantic_event_sources(zones={"graveyard"}):
            if source.owner not in host.active_seats or source.zone != "graveyard":
                continue
            record = host.card_record(source)
            if record is None:
                continue
            for program in _zone_change_programs_for_record(host, record, active_zone="graveyard"):
                if program.active_zone != "graveyard" or not program_matches_face(record, program, source):
                    continue
                for index, descriptor in enumerate(program.handlers):
                    if descriptor.get("handler_id") != EXTERNAL_ENTRY_COUNTER_HANDLER:
                        continue
                    if not program_static_component_is_applicable(host, program, source):
                        continue
                    spec = ExternalEntryCounterHandler().validate(descriptor)
                    if spec.amount_source != "fixed_one" or not spec.required_subtype or spec.schema_version != 1 or spec.add_mutant:
                        raise ZoneReplacementError("Invalid graveyard entry counter source")
                    subject_effects.extend(registry.source_replacement_effects(
                        descriptor, source_ref=source.ref, source_controller=source.owner,
                        component_id=f"{program.key}:{index}",
                        source_context=ExternalEntryCounterSourceSnapshot(
                            source.object_id, source.logical_object_id, source.owner, 1,
                        ),
                    ))
    for subject in subjects:
        card = prospective_objects.get(subject.object_id) or host.state.cards.get(subject.object_id)
        if card is None:
            raise ZoneReplacementError(
                "Affected zone-replacement source disappeared during snapshot"
            )
        record = host.card_record(card)
        if record is None:
            continue
        programs = _zone_change_programs_for_record(host, record, active_zone="all")
        subject_effects.extend(source_local_zone_replacement_effects(host, registry, record, card, subject, programs))
        if subject.destination != "battlefield":
            continue
        self_entry_effects.extend(granted_chapter_effects(subject, copy_possible=bool(copies[subject.object_id])))
        for program in programs:
            if not program_matches_face(
                record,
                program,
                card,
                prospective_name=(
                    subject.entry_face_id
                    if subject.entry_face_id != "front"
                    else None
                ),
            ) or not program_static_component_is_applicable(
                host,
                program,
                prospective_face_view(record, card, subject.entry_face_id),
                prospective_zone="battlefield",
                prospective_controller=subject.destination_controller,
            ):
                continue
            for descriptor_index, descriptor in enumerate(program.handlers):
                if descriptor.get("handler_id") == AMPLIFY_HANDLER:
                    self_entry_effects.extend(amplify_replacement_effects(host, subject, descriptor,
                        component_id=f"{program.key}:{descriptor_index}"))
                    continue
                self_entry_effects.extend(_printed_designations(
                    registry.subject_replacement_effects(
                        descriptor,
                        subject=subject,
                        component_id=f"{program.key}:{descriptor_index}",
                        host=host,
                        simultaneous_departures=simultaneous_departures,
                    ),
                    copy_possible=bool(copies[subject.object_id]),
                ))
    effects=(
                *ambient_effects,
                *owned_graveyard_turn_play_replacements(host, host.state.players),
                *flashed_back_subject_replacements(subject_cards, (subject.object_id for subject in subjects)),
                *harmonize_subject_replacements(subject_cards, (subject.object_id for subject in subjects)),
                *fixed_cast_lifecycle_subject_replacements(
                    subject_cards,
                    tuple(subject.object_id for subject in subjects),
                ),
                *cast_grant_rider_replacements(subject_cards, subjects),
                *intrinsic_effects,
                *generated_effects,
                *self_entry_effects,
                *(effect for subject in subjects for effect in granted_riot_entry_effects(
                    host, subject, subject_cards[subject.object_id])),
                *(effect for subject in subjects for effect in copies[subject.object_id]),
                *(effect for subject in subjects for effect in entry_reveal_replacement_effects(host, subject)),
                *(effect for subject in subjects for effect in entry_land_discard_effects(
                    host, subject, prospective_objects=prospective_objects)),
                *(effect for subject in subjects for effect in devour_replacement_effects(host, subject,prospective_objects=prospective_objects)),
                *collect_effect_discard_library_top_effects(host, subjects),
                *collect_noncast_creature_entry_exile_effects(host, subjects),
                *collect_entry_basic_land_sacrifice_effects(
                    host, subjects, prospective_objects=prospective_objects,
                ),
                *collect_turn_controlled_graveyard_exile_return_effects(host, subjects),
                *subject_effects,
    )
    try:
        commanders = prepare_commander_zone_replacements(subjects, effects)
    except CommanderZoneError as exc:raise ZoneReplacementError(str(exc)) from exc
    return tuple(sorted((*effects,*commanders),key=lambda effect:effect.effect_id))


@characteristic_read_method
def capture_zone_change_replacement_snapshot(
    host: ZoneReplacementHost,
    changes: Sequence[tuple[str, str]],
    *,
    destination_controllers: Mapping[str, str | None] | None = None,
    entry_characteristics: Mapping[str, Mapping[str, Any]] | None = None,
    effect_entry_counters: Mapping[
        str, Sequence[EffectEntryCounter]
    ] | None = None,
    self_entry_counter_amounts: Mapping[
        str, Mapping[str, int]
    ] | None = None,
    mana_colors_spent: Mapping[str, Sequence[str]] | None = None,
    requested_tapped: Mapping[str, bool] | None = None,
    entry_pay_life: Mapping[str, bool | None] | None = None,
    transition_kinds: Mapping[str, ZoneTransitionKind] | None = None,
    sources: Sequence[Any] | None = None,
    source_zones: Mapping[str, str] | None = None,
    error_type: type[Exception] = ZoneReplacementError,
    prospective_objects: Mapping[str, Any] | None = None,
    face_down_entry_objects: Mapping[str, Any] | None = None,
    discard_effect_origin: DiscardEffectOrigin | None = None,
) -> ZoneChangeReplacementSnapshot:
    """Capture every represented source and affected object before mutation."""

    (
        supplied,
        controllers,
        characteristics,
        effect_counters,
        cast_colors,
        tapped_requests,
        life_choices,
        kinds,
    ) = validated_zone_change_snapshot_inputs(
        host,
        changes,
        destination_controllers=destination_controllers,
        entry_characteristics=entry_characteristics,
        effect_entry_counters=effect_entry_counters,
        mana_colors_spent=mana_colors_spent,
        requested_tapped=requested_tapped,
        entry_pay_life=entry_pay_life,
        transition_kinds=transition_kinds,
        error_type=error_type,
    )
    frozen_amounts = dict(self_entry_counter_amounts or {})
    supplied_ids = {object_id for object_id, _destination in supplied}
    prospective = dict(prospective_objects or {})
    if set(prospective) - supplied_ids or any(
        key in host.state.cards
        or card.object_id != key
        or card.zone != "outside"
        or card.is_token is not True
        or card.owner not in host.active_seats
        or card.controller not in host.active_seats
        for key, card in prospective.items()
    ):
        raise error_type(
            "Prospective entry objects must be new outside-zone tokens bound to this batch"
        )
    face_down = dict(face_down_entry_objects or {})
    if face_down:
        from ..manifest import face_down_entry_source_zone, has_cloak_mask

    for key, card in face_down.items():
        current = host.state.cards.get(key)
        cloaked = has_cloak_mask(card)
        from ..morph import MORPH_FACE_DOWN_ANNOTATION, MORPH_FACE_DOWN_VALUES
        plain = (current is not None and current.zone == "graveyard" and current.object_kind == "card"
                 and not cloaked
                 and "manifested_card" not in card.annotations and "cloaked_card" not in card.annotations
                 and card.annotations.get(MORPH_FACE_DOWN_ANNOTATION) == MORPH_FACE_DOWN_VALUES)
        if (key not in supplied_ids or current is None or key in prospective
                or card.object_id != key or card.logical_object_id != current.logical_object_id
                or card.zone != current.zone or card.face_down is not True
                or not plain and not face_down_entry_source_zone(current.zone, cloaked=cloaked)
                or not plain and (card.annotations.get('manifested_card') != {'schema_version': 1} and not cloaked)
                or current.zone == 'hand' and (current.object_kind != 'card' or current.owner != controllers.get(key))
                or (key, 'battlefield') not in supplied):
            raise error_type('Face-down entry views require the current bound source-card incarnation')
    prospective.update(face_down)
    if any(
        object_id not in supplied_ids
        or not isinstance(amounts, Mapping)
        or any(
            type(component_id) is not str
            or not component_id
            or type(amount) is not int
            or amount < 0
            for component_id, amount in amounts.items()
        )
        for object_id, amounts in frozen_amounts.items()
    ):
        raise error_type(
            "Frozen self-entry counter amounts are malformed or unbound"
        )
    subjects = _zone_change_snapshot_subjects(
        host,
        supplied,
        destination_controllers=controllers,
        entry_characteristics=characteristics,
        effect_entry_counters=effect_counters,
        self_entry_counter_amounts=frozen_amounts,
        mana_colors_spent=cast_colors,
        requested_tapped=tapped_requests,
        entry_pay_life=life_choices,
        transition_kinds=kinds,
        error_type=error_type,
        prospective_objects=prospective,
        discard_effect_origin=(
            discard_effect_origin if getattr(host.state, "discard_effect_origin_version", None) == 1 else None
        ),
    )
    active_sources = active_zone_replacement_sources(
        host,
        sources=sources,
        source_zones=source_zones,
    )
    from .counter_permissions import collect_counter_permissions, entry_counter_permissions
    from .entry_admission import battlefield_entry_admission
    counter_permissions = collect_counter_permissions(host, sources=active_sources, source_zones=source_zones)
    def with_entry_facts(subject):
        current = host.state.cards.get(subject.object_id)
        admission = None if current is None else battlefield_entry_admission(
            host, current, subject.destination, face_down=subject.object_id in face_down,
        )
        if admission is not None and admission.prohibited:
            return replace(subject, entry_admission=admission)
        return replace(subject, entry_admission=admission, counter_permissions=entry_counter_permissions(
            host, subject, prospective.get(subject.object_id) or host.state.cards[subject.object_id],
            counter_permissions,
        ))

    subjects = tuple(with_entry_facts(subject) for subject in subjects)
    admitted = tuple(subject for subject in subjects if subject.entry_admission is None
                     or not subject.entry_admission.prohibited)
    try:
        snapshot=ZoneChangeReplacementSnapshot(
            revision=host.state.revision,
            event_sequence=host.state.event_sequence,
            apnap_order=tuple(host.apnap_order()),
            source_refs=tuple(source.ref for source in active_sources),
            subjects=subjects,
            effects=_zone_change_snapshot_effects(host, admitted, active_sources, prospective) if admitted else (),
        )
        return capture_devour_candidates(host,snapshot,error_type=error_type)
    except (SemanticNodeError, ZoneReplacementError) as exc:
        raise error_type(str(exc)) from exc




from .zone_preparation_results import prepared_from_zone_event as _prepared_from_event


def prepare_zone_change_replacement(
    host: ZoneReplacementHost,
    card: Any,
    destination: str,
    *,
    sources: Sequence[Any] | None = None,
    source_zones: Mapping[str, str] | None = None,
    destination_controller: str | None = None,
    entry_characteristics: Mapping[str, Any] | None = None,
    effect_entry_counters: Sequence[EffectEntryCounter] = (),
    self_entry_counter_amounts: Mapping[str, int] | None = None,
    mana_colors_spent: Sequence[str] = (),
    requested_tapped: bool = False,
    entry_pay_life: bool = False,
    transition_kind: ZoneTransitionKind = ZoneTransitionKind.ORDINARY,
    selections: Sequence[str | None | Mapping[str, Any]] = (),
    prepared: PreparedZoneChange | None = None,
    error_type: type[Exception] = ZoneReplacementError,
    discard_effect_origin: DiscardEffectOrigin | None = None,
) -> PreparedZoneChange:
    """Resolve ambient destination replacements before a zone mutation."""

    if prepared is not None:
        record = host.card_record(card)
        prospective_name = str(
            (entry_characteristics or {}).get("name") or ""
        )
        entry_face_id = (
            selected_face_id(
                record,
                card,
                prospective_name=prospective_name or None,
            )
            if record is not None
            else "front"
        )
        effective_destination_controller = (
            destination_controller
            if destination_controller is not None
            else card.controller if card.zone == "stack" else card.owner
        )
        if (
            prepared.object_id != card.object_id
            or prepared.logical_object_id != card.logical_object_id
            or prepared.origin != card.zone
            or prepared.requested_destination != destination
            or prepared.destination_controller
            != effective_destination_controller
            or prepared.entry_face_id != entry_face_id
            or prepared.state_revision != host.state.revision
            or prepared.requested_tapped is not requested_tapped
            or prepared.requested_entry_pay_life is not entry_pay_life
            or prepared.transition_kind is not transition_kind
        ):
            raise error_type(
                "Prepared zone replacement does not match the proposed move"
            )
        if selections:
            raise error_type(
                "Replacement selections cannot modify a prepared zone move"
            )
        return prepared
    return prepare_zone_change_replacement_batch(
        host,
        ((card.object_id, destination),),
        destination_controllers=(
            {card.object_id: destination_controller}
            if destination_controller is not None
            else None
        ),
        entry_characteristics=(
            {card.object_id: entry_characteristics}
            if entry_characteristics is not None
            else None
        ),
        effect_entry_counters=(
            {card.object_id: tuple(effect_entry_counters)}
            if effect_entry_counters
            else None
        ),
        self_entry_counter_amounts=(
            {card.object_id: self_entry_counter_amounts}
            if self_entry_counter_amounts is not None
            else None
        ),
        mana_colors_spent=(
            {card.object_id: tuple(mana_colors_spent)}
            if mana_colors_spent
            else None
        ),
        requested_tapped={card.object_id: requested_tapped},
        entry_pay_life={card.object_id: entry_pay_life},
        transition_kinds={card.object_id: transition_kind},
        discard_effect_origin=discard_effect_origin,
        sources=sources,
        source_zones=source_zones,
        selections=selections,
        error_type=error_type,
    )[card.object_id]


def prepare_zone_change_replacement_batch(
    host: ZoneReplacementHost,
    changes: Sequence[tuple[str, str]],
    *,
    sources: Sequence[Any] | None = None,
    source_zones: Mapping[str, str] | None = None,
    destination_controllers: Mapping[str, str | None] | None = None,
    entry_characteristics: Mapping[
        str, Mapping[str, Any]
    ] | None = None,
    effect_entry_counters: Mapping[
        str, Sequence[EffectEntryCounter]
    ] | None = None,
    self_entry_counter_amounts: Mapping[
        str, Mapping[str, int]
    ] | None = None,
    mana_colors_spent: Mapping[str, Sequence[str]] | None = None,
    requested_tapped: Mapping[str, bool] | None = None,
    entry_pay_life: Mapping[str, bool | None] | None = None,
    transition_kinds: Mapping[str, ZoneTransitionKind] | None = None,
    selections: Sequence[str | None | Mapping[str, Any]] = (),
    error_type: type[Exception] = ZoneReplacementError,
    discard_effect_origin: DiscardEffectOrigin | None = None,
) -> dict[str, PreparedZoneChange]:
    """Resolve one immutable simultaneous batch before mutating any object."""

    def capture(controllers):
        return capture_zone_change_replacement_snapshot(
            host, changes, destination_controllers=controllers, entry_characteristics=entry_characteristics,
            effect_entry_counters=effect_entry_counters, self_entry_counter_amounts=self_entry_counter_amounts,
            mana_colors_spent=mana_colors_spent, requested_tapped=requested_tapped,
            entry_pay_life=entry_pay_life, transition_kinds=transition_kinds, sources=sources,
            source_zones=source_zones, error_type=error_type, discard_effect_origin=discard_effect_origin,
        )

    return prepare_controlled_entry_batch(
        host, capture=capture, prepare=prepare_zone_change_replacement_snapshot,
        destination_controllers=destination_controllers, selections=selections, error_type=error_type,
    )


def prepare_zone_change_replacement_snapshot(
    snapshot: ZoneChangeReplacementSnapshot,
    *,
    selections: Sequence[str | None | Mapping[str, Any]] = (),
    error_type: type[Exception] = ZoneReplacementError,
    event_ids: Mapping[str, str] | None = None,
    host=None,
    prospective_objects=None,
    prepare_entry_discards=True,
) -> dict[str, PreparedZoneChange]:
    """Resolve the captured zone choices and their staged life results."""
    from .zone_life_followup import prepare_zone_life_followups, split_zone_life_selections

    zone, life = split_zone_life_selections(selections)
    prepared = _prepare_zone_change_snapshot(
        snapshot, selections=zone, error_type=error_type, event_ids=event_ids, host=host,
        prospective_objects=prospective_objects, prepare_entry_discards=prepare_entry_discards,
    )
    _reserve_prepared_entry_costs(snapshot, prepared, error_type)
    return prepare_zone_life_followups(host, prepared, life, error_type=error_type)


def _reserve_prepared_entry_costs(snapshot, prepared, error_type):
    """Check the union of nested payments against the original simultaneous moves."""
    from ..replacement.model import ReplacementEffectError
    from .zone_replacement_inputs import snapshot_entry_scope

    from .zone_life_followup import _all_zone_plans

    # Share the life planner's traversal, omitting only each top-level move.
    payments = tuple(
        child.object_id for root in prepared.values()
        for child in _all_zone_plans((root,)) if child is not root
    )
    if payments:
        try:
            snapshot_entry_scope(snapshot).reserve_zone_changes(payments)
        except ReplacementEffectError as exc:
            # A hidden payment identity must never be included in a choice error.
            raise error_type("Simultaneous entry costs require distinct available objects") from exc


def _prepare_zone_change_snapshot(
    snapshot: ZoneChangeReplacementSnapshot, *, selections=(), error_type=ZoneReplacementError,
    event_ids=None, host=None, prospective_objects=None, prepare_entry_discards=True,
):
    """Resolve only zone choices, including their nested entry costs."""
    if not isinstance(snapshot, ZoneChangeReplacementSnapshot):
        raise error_type(
            "Zone replacement preparation requires an immutable snapshot"
        )
    if event_ids is not None:
        refs = {subject.object_ref for subject in snapshot.subjects}
        if (not isinstance(event_ids, Mapping) or set(event_ids) != refs
                or len(refs) != len(snapshot.subjects)
                or any(type(value) is not str or not value for value in event_ids.values())
                or len(set(event_ids.values())) != len(event_ids)):
            raise error_type('Explicit zone event identities must cover each original subject exactly once')
    denied = tuple(subject for subject in snapshot.subjects if subject.entry_admission is not None
                   and subject.entry_admission.prohibited)
    if denied:
        from .zone_replacement_inputs import zone_change_snapshot_event

        prepared = {}
        for subject in denied:
            event = zone_change_snapshot_event(snapshot, subject)
            unchanged = replace(
                event, event_id=event.event_id if event_ids is None else event_ids[subject.object_ref],
                payload={**event.payload, "destination": subject.origin},
            )
            prepared[subject.object_id] = _prepared_from_event(
                subject, unchanged, state_revision=snapshot.revision, event_sequence=snapshot.event_sequence,
                effects=(), journal=(),
            )
        admitted = tuple(subject for subject in snapshot.subjects if subject not in denied)
        if not admitted:
            if selections:
                raise error_type("A prohibited entry has no replacement choice")
            return prepared
        admitted_event_ids = None if event_ids is None else {
            subject.object_ref: event_ids[subject.object_ref]
            for subject in admitted if subject.object_ref in event_ids
        }
        # The caller stages life choices once across the whole prepared batch.
        return {**prepared, **_prepare_zone_change_snapshot(
            replace(snapshot, subjects=admitted), selections=selections, error_type=error_type,
            event_ids=admitted_event_ids, host=host, prospective_objects=prospective_objects,
            prepare_entry_discards=prepare_entry_discards,
        )}
    from .entry_cost_preparation import prepare_special_entry_costs
    costs = prepare_special_entry_costs(snapshot, host=host, selections=selections,
        error_type=error_type, prospective_objects=prospective_objects, event_ids=event_ids,
        prepare_entry_discards=prepare_entry_discards)
    if costs is not None:
        return costs
    events = zone_change_snapshot_events(snapshot)
    if event_ids is not None:
        events = tuple(replace(event, event_id=event_ids[event.payload['object_ref']]) for event in events)
    applicable = tuple(
        (subject, event)
        for subject, event in zip(snapshot.subjects, events, strict=True)
        if replacement_choice(event, snapshot.effects) is not None
    )
    if not applicable:
        if selections:
            raise error_type(
                "Replacement selections were supplied without an applicable "
                "zone-change replacement"
            )
        return {
            subject.object_id: _prepared_from_event(
                subject,
                event,
                state_revision=snapshot.revision,
                event_sequence=snapshot.event_sequence,
                effects=snapshot.effects,
                journal=(),
            )
            for subject, event in zip(snapshot.subjects, events, strict=True)
        }
    applicable_subjects = tuple(subject for subject, _event in applicable)
    applicable_events = tuple(event for _subject, event in applicable)
    progress = advance_replacement_batch(
        ReplacementEventBatch(
            batch_id=(
                f"replacement:zone.batch:{snapshot.revision}:"
                f"{snapshot.event_sequence + 1}"
            ),
            events=applicable_events,
            apnap_order=snapshot.apnap_order,
        ),
        snapshot.effects,
        selections=tuple(selections),
        allow_bound_single_event=event_ids is not None,
    )
    if progress.pending is not None:
        raise ReplacementChoiceRequired(
            batch=progress.batch,
            effects=snapshot.effects,
            pending=progress.pending,
        )
    prepared: dict[str, PreparedZoneChange] = {
        subject.object_id: _prepared_from_event(
            subject,
            event,
            state_revision=snapshot.revision,
            event_sequence=snapshot.event_sequence,
            effects=snapshot.effects,
            journal=(),
        )
        for subject, event in zip(snapshot.subjects, events, strict=True)
    }
    for subject, event in zip(
        applicable_subjects,
        progress.batch.events,
        strict=True,
    ):
        event_journal = tuple(
            selection
            for selection in progress.batch.journal
            if selection.event_id == event.event_id
        )
        prepared[subject.object_id] = _prepared_from_event(
            subject,
            event,
            state_revision=snapshot.revision,
            event_sequence=snapshot.event_sequence,
            effects=snapshot.effects,
            journal=event_journal,
        )
    return prepared


def resolve_zone_change_replacements(
    *,
    event_id: str,
    object_id: str,
    owner: str,
    controller: str | None,
    origin: str,
    destination: str,
    is_card_object: bool,
    effects: Sequence[ReplacementEffect],
    apnap_order: Sequence[str],
    selections: Sequence[str | None | Mapping[str, Any]] = (),
    object_ref: str | None = None,
    logical_object_id: str | None = None,
    object_types: Sequence[str] = (),
    destination_controller: str | None = None,
) -> ZoneChangeReplacementResolution:
    event = ReplaceableEvent(
        event_id=event_id,
        kind="zone.change",
        affected_player=None,
        affected_object=AffectedObject(
            object_id=object_id,
            owner=owner,
            controller=controller,
        ),
        payload={
            "origin": origin,
            "destination": destination,
            "destination_controller": (
                destination_controller
                if destination_controller is not None
                else controller
            ),
            "object_kind": "card" if is_card_object else "noncard",
            "object_ref": object_ref or object_id,
            "object_types": sorted(set(object_types)),
            "logical_object_id": logical_object_id or object_id,
            "owner": owner,
        },
    )
    progress = advance_replacement_batch(
        ReplacementEventBatch(
            batch_id=f"replacement:{event_id}",
            events=(event,),
            apnap_order=tuple(apnap_order),
        ),
        tuple(effects),
        selections=tuple(selections),
    )
    resolved_event = progress.batch.events[0]
    return ZoneChangeReplacementResolution(
        batch=progress.batch,
        event=resolved_event,
        effects=tuple(effects),
        journal=progress.batch.journal,
        pending=progress.pending,
    )
