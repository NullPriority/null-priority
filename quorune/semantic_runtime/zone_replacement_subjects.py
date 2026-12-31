from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any, Mapping, Sequence

from ..card_program_faces import selected_face_id
from ..characteristic_read_frames import characteristic_read_method
from ..commander_zones import capture_composed_commander_zone_components
from ..composition_replacements import capture_composed_card_zone_components
from ..discard_effect_origin import DiscardEffectOrigin
from ..entry_counters import EffectEntryCounter, EntryCounterError
from ..entry_state_metrics import controller_basic_land_types
from ..read_ahead import read_ahead_entry_handler_descriptor
from ..replacement_effects import ReplacementClass, ReplacementEffect
from ..turn_history import opponent_damage_total_this_turn
from ..zone_trigger_events import ZoneTransitionKind
from .context import SemanticNodeError
from .entry_choices import ReadAheadEntryChoiceHandler
from .multikicker import prospective_multikicker_fields
from .self_entry_counters import subject_dynamic_self_entry_amounts
from .zone_replacement_inputs import (
    fixed_entry_condition_metrics,
    intrinsic_saga_aware_entry_preview,
    subject_entry_counter_fields,
    zone_change_subject_card,
    zone_change_subject_characteristics,
)
from .zone_replacement_model import ZoneChangeSubjectSnapshot, ZoneReplacementError

if TYPE_CHECKING:
    from .zone_replacement_registry import ZoneReplacementHost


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
    from .zone_replacements import _zone_change_programs_for_record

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

    fields = {kind.event_field for kind in EntryDesignationKind} | {"entry_linked_life"}
    return tuple(
        replace(effect, conditions={**effect.conditions, "entry_copy_form": {"eq": None}})
        if "entry_copy_form" not in effect.conditions and any(
            isinstance(op, SetField) and op.field in fields for op in effect.operations
        ) else effect
        for effect in effects
    )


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
