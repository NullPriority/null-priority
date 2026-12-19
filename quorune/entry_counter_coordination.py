from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Mapping, Protocol, Sequence

from .errors import StateInvariantError
from .entry_counter_model import DYNAMIC_SELF_ENTRY_AMOUNTS_CONTEXT
from .semantic_runtime.self_entry_counters import (
    dynamic_self_entry_counter_amounts,
)
from .semantic_runtime.zone_replacements import (
    PreparedZoneChange,
    prepare_zone_change_replacement,
)
from .replacement_effects import (
    ReplacementChoiceRequired,
    ReplacementContinuation,
    replacement_choice_payload,
)


_PILOT_ROLE = "pilot"


class EntryCounterCoordinationHost(Protocol):
    permissions: Any
    state: Any

    def _semantic_frame(
        self,
        item: Any,
        *,
        instruction_pointer: int,
        pending_choice_id: str | None = None,
    ) -> dict[str, Any]: ...

    def _validate_semantic_frame(
        self, frame: Mapping[str, Any], item: Any
    ) -> None: ...

    def _continue_resolution(
        self,
        *,
        stack_ref: str,
        effects: list[dict[str, Any]],
        destination: str | None,
        note: str,
        instruction_pointer: int = 0,
        entry_replacement_selections: Sequence[
            str | Mapping[str, Any]
        ] = (),
    ) -> None: ...


@dataclass(frozen=True, slots=True)
class ResolvingEntryPreparation:
    destination: str | None
    replacement: PreparedZoneChange | None
    suspended: bool = False


def prepare_resolving_entry_replacement(
    host: EntryCounterCoordinationHost,
    *,
    item: Any,
    destination: str | None,
    note: str,
    instruction_pointer: int,
    selections: Sequence[str | Mapping[str, Any]],
    error_type: type[Exception],
) -> ResolvingEntryPreparation:
    """Prepare a resolving spell's final move or suspend once."""

    failed_face_entry = False
    entry_card: Any | None = None
    entry_destination: str | None = None
    entry_characteristics: Mapping[str, Any] | None = None
    prospective_name: str | None = None
    if item.context.get("copy_permanent_spell"):
        if not item.card_object_id:
            raise StateInvariantError(
                "A permanent spell copy requires a copy object"
            )
        entry_card = host.state.cards[item.card_object_id]
        entry_destination = "battlefield"
        entry_characteristics = copy.deepcopy(
            dict(item.context.get("copy_permanent_characteristics", {}))
        )
    elif item.card_object_id:
        candidate = host.state.cards[item.card_object_id]
        if candidate.zone == "stack":
            entry_card = candidate
            entry_destination = (
                destination or item.default_destination or "graveyard"
            )
            if entry_destination == "battlefield":
                from .entry_counters import capture_prospective_entry_characteristics
                from .permanent_transform import physical_entry_plan

                chosen_face = item.chosen_face
                arrival = physical_entry_plan(host, entry_card, chosen_face)
                if arrival.destination is None:
                    raise error_type("Resolving double-faced spell lost its selected face")
                entry_destination = arrival.destination
                failed_face_entry = arrival.destination == "graveyard"
                entry_face = arrival.face
                if entry_destination == "battlefield" and entry_face != chosen_face:
                    prospective_name = entry_face
                    entry_characteristics, _ = capture_prospective_entry_characteristics(
                        host, card=entry_card, enter_face=entry_face,
                    )
    if entry_card is None or entry_destination is None:
        return ResolvingEntryPreparation(None, None)
    raw_amounts = item.context.get(DYNAMIC_SELF_ENTRY_AMOUNTS_CONTEXT)
    if raw_amounts is None:
        frozen_amounts = dict(
            dynamic_self_entry_counter_amounts(
                host,
                card=entry_card,
                destination=entry_destination,
                destination_controller=item.controller,
                mana_colors_spent=item.mana_colors_spent,
                prospective_name=prospective_name,
            )
        )
        if frozen_amounts:
            item.context[DYNAMIC_SELF_ENTRY_AMOUNTS_CONTEXT] = dict(
                frozen_amounts
            )
    elif (
        not isinstance(raw_amounts, Mapping)
        or any(
            type(component_id) is not str
            or not component_id
            or type(amount) is not int
            or amount < 0
            for component_id, amount in raw_amounts.items()
        )
    ):
        raise error_type("Frozen dynamic entry counter amounts are malformed")
    else:
        frozen_amounts = dict(raw_amounts)
    try:
        from .rules.buyback_exit import prepare_buyback_exit

        buyback = prepare_buyback_exit(
            host, item=item, card=entry_card, destination=entry_destination,
            selections=selections, error_type=error_type,
        )
        if buyback is not None:
            return ResolvingEntryPreparation(buyback.requested_destination, buyback)
        lifecycle = item.context.get("fixed_cast_lifecycle")
        requested_tapped = bool(
            isinstance(lifecycle, Mapping)
            and lifecycle.get("kind") == "sneak"
        )
        from .entry_copy import restore_prepared_copy_entry
        retained = item.context.get('copied_aura_prepared_entry')
        from .rules.death_cast_permissions import qualified_death_entry_counters
        from .rules.impending import impending_entry_counters
        from .rules.casting.mana_spend_entry import paid_commander_entry_counters, paid_creature_entry_counters
        from .rules.next_creature_cast_entry import next_creature_cast_entry_counters

        counters = (
            *qualified_death_entry_counters(host, item),
            *impending_entry_counters(item, entry_card, entry_destination),
            *paid_commander_entry_counters(item, entry_card, entry_destination),
            *paid_creature_entry_counters(item, entry_card, entry_destination),
            *next_creature_cast_entry_counters(item, entry_card, entry_destination),
        )
        prepared = prepare_zone_change_replacement(
            host,
            entry_card,
            entry_destination,
            destination_controller=item.controller,
            entry_characteristics=entry_characteristics,
            effect_entry_counters=() if failed_face_entry else counters,
            self_entry_counter_amounts=(
                frozen_amounts if frozen_amounts and not failed_face_entry else None
            ),
            mana_colors_spent=item.mana_colors_spent,
            requested_tapped=requested_tapped,
            selections=() if retained is not None else tuple(selections),
            prepared=(restore_prepared_copy_entry(retained, revision=host.state.revision)
                if retained is not None else None),
            error_type=error_type,
        )
    except ReplacementChoiceRequired as required:
        issue_resolving_entry_replacement_choice(
            host,
            item=item,
            destination=destination,
            note=note,
            instruction_pointer=instruction_pointer,
            selections=selections,
            required=required,
        )
        return ResolvingEntryPreparation(
            entry_destination,
            None,
            suspended=True,
        )
    from .copied_aura_entry import prepare_copied_aura_entry_choice
    if prepare_copied_aura_entry_choice(host, item=item, card=entry_card, prepared=prepared,
            destination=destination, note=note, instruction_pointer=instruction_pointer,
            selections=selections, error_type=error_type):
        return ResolvingEntryPreparation(entry_destination, None, suspended=True)
    return ResolvingEntryPreparation(entry_destination, prepared)


def issue_resolving_entry_replacement_choice(
    host: EntryCounterCoordinationHost,
    *,
    item: Any,
    destination: str | None,
    note: str,
    instruction_pointer: int,
    selections: Sequence[str | Mapping[str, Any]],
    required: ReplacementChoiceRequired,
) -> None:
    """Suspend a permanent's final as-enters transaction before mutation."""

    from .land_entry_coordination import validate_pending_entry_origins
    validate_pending_entry_origins(host.state, required.batch, error_type=StateInvariantError)
    pending = required.pending
    chooser = pending.choice.chooser
    decision = host.permissions.issue(
        kind="replacement.order",
        role=_PILOT_ROLE,
        actors=[chooser],
        allowed_actions=["choose"],
        payload_by_actor={
            chooser: replacement_choice_payload(
                pending, required.effects
            )
        },
        continuation={
            "replacement_resume_kind": "resolving_entry",
            "stack_ref": item.ref,
            "destination": destination,
            "note": note,
            "instruction_pointer": instruction_pointer,
            "semantic_frame": host._semantic_frame(
                item,
                instruction_pointer=instruction_pointer,
            ),
            "replacement_selections": [
                dict(value) if isinstance(value, Mapping) else value
                for value in selections
            ],
            "replacement_batch": required.batch.to_dict(),
            "replacement_effects": [
                effect.to_dict() for effect in required.effects
            ],
        },
    )
    decision.continuation["semantic_frame"]["pending_choice_id"] = (
        decision.decision_id
    )


def resume_resolving_entry_replacement(
    host: EntryCounterCoordinationHost,
    restored: ReplacementContinuation,
    selection: str | Mapping[str, Any],
    *,
    error_type: type[Exception],
) -> None:
    item = next(
        (
            candidate
            for candidate in host.state.stack
            if candidate.ref == restored.stack_ref
        ),
        None,
    )
    if item is None:
        raise error_type(
            "Entry replacement continuation stack object no longer exists"
        )
    from .land_entry_coordination import validate_pending_entry_origins
    validate_pending_entry_origins(host.state, restored.batch, error_type=error_type)
    host._validate_semantic_frame(restored.thaw_semantic_frame(), item)
    host._continue_resolution(
        stack_ref=item.ref,
        effects=[],
        destination=restored.destination,
        note=restored.note,
        instruction_pointer=restored.instruction_pointer,
        entry_replacement_selections=(
            *restored.replacement_selections,
            selection,
        ),
    )


__all__ = [
    "issue_resolving_entry_replacement_choice",
    "prepare_resolving_entry_replacement",
    "ResolvingEntryPreparation",
    "resume_resolving_entry_replacement",
]
