"""Batch preflight retains selected Aura attachments and Siege protectors."""

from dataclasses import dataclass

from ..aura import preflight_aura_zone_move
from ..aura.model import AuraEntryChoiceRequired
from ..entry_copy import copied_entry_preview
from ..entry_counters import EntryCounterError, battle_protector_plan, prospective_battle_entry_protector
from ..errors import GameRuleError
from .room_copy_values import room_copy_characteristics
from ..entry_counters import capture_prospective_entry_characteristics


@dataclass(frozen=True, slots=True)
class BatchEntryChoice:
    kind: str
    actor: str
    object_ref: str
    object_id: str
    logical_object_id: str
    options: tuple[str, ...]

    def __post_init__(self):
        if (self.kind not in {"attachment", "protector", "timestamp"}
                or any(type(value) is not str or not value for value in
                       (self.actor, self.object_ref, self.object_id, self.logical_object_id))
                or not isinstance(self.options, tuple) or not self.options
                or any(type(value) is not str or not value for value in self.options)
                or len(set(self.options)) != len(self.options)):
            raise ValueError("A batch entry choice must bind one live entrant and its legal options")


class BatchEntryChoiceRequired(GameRuleError):
    def __init__(self, choice):
        self.choice = choice
        super().__init__("The simultaneous arrival requires a legal entry choice")


def _entry_choice(kind, actor, card, options):
    return BatchEntryChoice(kind, actor, card.ref, card.object_id, card.logical_object_id, tuple(options))


def _entry_preview(host, card, replacement, data):
    copied = copied_entry_preview(card, replacement)
    if copied is None:
        return card, data, None
    return copied, room_copy_characteristics(copied, replacement.event.payload["entry_copy"]), host._compiled_enchant_spec(copied)


def preflight_batch_auras(host, changes, prepared, characteristics, controllers, targets, log, *, capture_choices):
    admitted = []
    for object_id, destination in changes:
        card = host.state.cards[object_id]
        replacement = prepared[object_id]
        data = characteristics.get(object_id, {})
        subject, data, spec = _entry_preview(host, card, replacement, data) if capture_choices else (card, data, None)
        try:
            plan = preflight_aura_zone_move(
                host, subject, destination=replacement.destination, requested_destination=destination,
                destination_type_line=str(data.get("type_line") or ""), enter_face=None,
                prospective_characteristics=data,
                enchant_spec=spec, controller=controllers.get(object_id),
                target_ref=targets.get(object_id), resolving_as_spell=False,
                origin=card.zone, log=log, error_type=GameRuleError,
            )
        except AuraEntryChoiceRequired as required:
            if not capture_choices:
                raise
            raise BatchEntryChoiceRequired(_entry_choice(
                "attachment", required.plan.controller, card, required.plan.legal_target_refs,
            )) from required
        if capture_choices and targets.get(object_id) is not None and plan.entry_plan is not None:
            from ..aura.runtime import aura_choice_refs
            if not aura_choice_refs(host, plan.entry_plan.controller, (targets[object_id],)):
                raise GameRuleError("The selected Aura attachment is outside the chooser's range")
        if capture_choices and targets.get(object_id) is not None and plan.remain_in_origin:
            raise GameRuleError("The selected Aura attachment changed before simultaneous entry")
        if not plan.remain_in_origin:
            admitted.append((object_id, destination))
    return tuple(admitted)


def preflight_batch_protectors(host, changes, prepared, controllers, faces, protectors):
    for object_id, _ in changes:
        result = prepared[object_id]
        if result.destination != "battlefield":
            continue
        card = host.state.cards[object_id]
        data, _ = capture_prospective_entry_characteristics(host, card=card, enter_face=faces.get(object_id))
        _, data, _ = _entry_preview(host, card, result, data)
        types, subtypes, _ = host._type_parts(str(data.get("type_line") or ""))
        if "battle" not in types:
            continue
        controller = controllers.get(object_id) or card.owner
        selected = protectors.get(object_id)
        if selected is None:
            try:
                plan = battle_protector_plan(
                    card_types=types, subtypes=subtypes, controller=controller,
                    protector=None, active_seats=host.active_seats, state=host.state, entry=True,
                )
            except EntryCounterError as exc:
                raise GameRuleError(str(exc)) from exc
            if plan.action == "choose":
                raise BatchEntryChoiceRequired(_entry_choice("protector", controller, card, plan.candidates))
            continue
        prospective_battle_entry_protector(
            destination=result.destination, entry_characteristics=data, controller=controller,
            supplied_protector=selected, active_seats=host.active_seats, state=host.state,
            error_type=GameRuleError,
        )


def read_entry_timestamp_version(data):
    if "entry_timestamp_version" not in data:
        return None
    version = data["entry_timestamp_version"]
    if type(version) is not int or version != 1:
        raise ValueError("Unsupported entry timestamp version")
    return version


def validate_timestamp_permutation(order, refs):
    from ..transform_order_model import TransformTimestampContinuation, TransformTimestampModelError

    try:
        TransformTimestampContinuation.validate_order(order, refs)
    except TransformTimestampModelError as exc:
        raise GameRuleError("Order every simultaneous entrant exactly once") from exc


def ordered_graveyard_batch(host, changes, prepared, orders):
    """Keep hidden arrivals out of public order prompts and historical batches on their old clock."""
    from .name_stickers import PLACEMENTS

    return (len(changes) > 1 and getattr(host.state, "entry_timestamp_version", None) == 1
            and all(prepared[oid].destination == "graveyard" and host.state.cards[oid].zone == "battlefield"
                    and host.state.cards[oid].is_card_object for oid, _ in changes)
            and (orders is not None or any(PLACEMENTS in host.state.cards[oid].annotations for oid, _ in changes)))


def entry_timestamp_order(host, changes, prepared, orders, *, graveyard=False):
    """Bind responses to the actual post-replacement controllers in live APNAP order."""
    implicit = orders is None
    version = getattr(host.state, "entry_timestamp_version", None)
    if implicit:
        if version is None or len(changes) < 2:
            return ()
        orders = ()
    if type(version) is not int or version != 1 or not isinstance(orders, tuple):
        raise GameRuleError("Invalid simultaneous entry timestamp version or orders")
    seats = tuple(host.apnap_order())
    groups = {seat: [] for seat in seats}
    by_ref = {}
    for oid, _ in changes:
        move = prepared[oid]
        card = host.state.cards[oid]
        if not graveyard and (move.destination != "battlefield" or card.zone == "battlefield"):
            continue
        actor = card.owner if graveyard else (move.resolved_destination_controller or card.owner)
        if actor not in groups or card.ref in by_ref or len(groups) != len(seats):
            raise GameRuleError("Invalid simultaneous entry controller or reference")
        groups[actor].append(card.ref)
        by_ref[card.ref] = card
    # A caller without a choice continuation may still have a unique
    # order. Never infer a player's permutation from physical move order.
    if implicit and any(len(group) > 1 for group in groups.values()):
        return ()
    ordered = []
    index = 0
    for actor, refs in groups.items():
        if len(refs) > 1:
            if index == len(orders):
                raise BatchEntryChoiceRequired(_entry_choice("timestamp", actor, by_ref[refs[0]], refs))
            row = orders[index]
            if not isinstance(row, tuple) or len(row) != 2 or row[0] != actor:
                raise GameRuleError("Simultaneous entry timestamp controller changed")
            validate_timestamp_permutation(row[1], refs)
            refs = row[1]
            index += 1
        ordered.extend(by_ref[ref].object_id for ref in refs)
    if index != len(orders):
        raise GameRuleError("Unexpected simultaneous entry timestamp order")
    return tuple(ordered) if len(ordered) > 1 else ()
