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
from ..rules.damage_death_exile import (
    STATIC_SOURCE_DAMAGE_DEATH_EXILE_CAPABILITY,
    StaticSourceDamageDeathExileHandler,
    damage_death_exile_replacements,
)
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
    EntryNumberDesignationHandler, LinkedLifeEntryHandler, LimitedCreatureTypeEntryDesignationHandler, LinkedCardTypeEntryHandler,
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


from .graveyard_exile import (
    GraveyardExileCreateTokenHandler, GraveyardExileReplacementHandler, GraveyardExileTokenTriggerHandler,
)
from .linked_graveyard_exile import LinkedDeathExileLifeHandler, LinkedGraveyardExileReplacementHandler
from ..rules.zone_replacement_publication import log_applied_zone_replacements
from .zone_preparation_results import prepared_from_zone_event as _prepared_from_event
from .zone_replacement_preparation import (
    _prepare_zone_change_snapshot,
    _reserve_prepared_entry_costs,
    prepare_zone_change_replacement,
    prepare_zone_change_replacement_batch,
    prepare_zone_change_replacement_snapshot,
    resolve_zone_change_replacements,
)
from .zone_replacement_registry import (
    _COUNTERS_FIELD,
    _DESTINATION_HANDLER_ID,
    ZoneChangeReplacementRegistry,
    ZoneDestinationReplacementHandler,
    ZoneReplacementHost,
)
from .zone_replacement_subjects import (
    _compleated_counters,
    _compleated_entry,
    _printed_designations,
    _zone_change_snapshot_subjects,
    granted_chapter_effects,
)


@lru_cache(maxsize=1)
def default_zone_change_replacement_registry(
) -> ZoneChangeReplacementRegistry:
    from .chosen_basic_land_entry import ChosenBasicLandEntryHandler
    from ..rules.chosen_basic_land_type_aura import ChosenBasicLandTypeAuraEntryHandler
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
            LinkedLifeEntryHandler(),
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
            ChosenBasicLandTypeAuraEntryHandler(),
            EntryCopyHandler(),
            *(entry_copy_handler(version) for version in range(2, 18)),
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
            *(
                (StaticSourceDamageDeathExileHandler(),)
                if capabilities.capability(STATIC_SOURCE_DAMAGE_DEATH_EXILE_CAPABILITY) is not None
                else ()
            ),
            *intrinsic_entry_counter_handlers(),
            SunburstEntryCounterHandler(),
            ZoneDestinationReplacementHandler(),
            GraveyardExileReplacementHandler(),
            LinkedGraveyardExileReplacementHandler(),
            LinkedDeathExileLifeHandler(),
            GraveyardExileTokenTriggerHandler(),
            GraveyardExileCreateTokenHandler(),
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
        from .static_control_07_runtime import eighth_doctor_ltb_exile_replacements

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
        _collect_kicked_entry_replacements(host, subject, card, record, self_entry_effects)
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
        from ..manifest import authorized_manifest_exile_entry, face_down_entry_source_zone, has_cloak_mask

    for key, card in face_down.items():
        current = host.state.cards.get(key)
        cloaked = has_cloak_mask(card)
        from ..morph import MORPH_FACE_DOWN_ANNOTATION, MORPH_FACE_DOWN_VALUES
        plain = (current is not None and current.zone == "graveyard" and current.object_kind == "card"
                 and not cloaked
                 and "manifested_card" not in card.annotations and "cloaked_card" not in card.annotations
                 and card.annotations.get(MORPH_FACE_DOWN_ANNOTATION) == MORPH_FACE_DOWN_VALUES)
        pile = (current is not None and current.zone == "exile" and current.face_down and not cloaked
                and controllers.get(key) is not None and authorized_manifest_exile_entry(current, controllers[key]))
        if (key not in supplied_ids or current is None or key in prospective
                or card.object_id != key or card.logical_object_id != current.logical_object_id
                or card.zone != current.zone or card.face_down is not True
                or not plain and not pile and not face_down_entry_source_zone(current.zone, cloaked=cloaked)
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


# Top-level assignments preserve static AST exports for capability resolution.
from .zone_replacement_preparation import prepare_zone_change_replacement_snapshot as _cap_export_prepare_zone_change_replacement_snapshot
from .zone_replacement_registry import ZoneDestinationReplacementHandler as _cap_export_ZoneDestinationReplacementHandler
ZoneDestinationReplacementHandler = _cap_export_ZoneDestinationReplacementHandler
prepare_zone_change_replacement_snapshot = _cap_export_prepare_zone_change_replacement_snapshot


def _collect_kicked_entry_replacements(host, subject, card, record, self_entry_effects):
    if subject.origin == "stack" and subject.cast_option == "kicked":
        from ..rules.variable_kicker_effects import variable_kicker_entry_effects_from_program
        for effect_program in host.semantics.programs_for_oracle(record.oracle_id):
            if (
                effect_program.active_zone == "all"
                and effect_program.event == "zone.change"
                and getattr(effect_program, "effects", ())
                and host.semantic_program_is_current_trusted(effect_program)
            ):
                self_entry_effects.extend(
                    variable_kicker_entry_effects_from_program(
                        host, card, subject, effect_program, component_id=f"{effect_program.key}:fx",
                    )
                )
