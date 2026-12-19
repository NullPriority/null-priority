"""Immutable announced-X graveyard choices and the exiles they actually create."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..errors import GameRuleError
from ..linked_exile_return_model import ExiledObjectIdentity
from .graveyard_entry_copy import GraveyardCopyCard, _is_graveyard_creature, graveyard_copy_candidates


LINKED_GRAVEYARD_ENTRY_HANDLER = "replacement.zone.linked-graveyard-exile.v1"
LINKED_GRAVEYARD_ENTRY_CAPABILITY = "zone.entry.announced_x_linked_graveyard_exile"
LINKED_GRAVEYARD_ENTRY_DEPENDENCIES = (
    LINKED_GRAVEYARD_ENTRY_CAPABILITY, "counter.producer.effect_entry",
    "counter.placement.quantity_replacement", "zone.exile.linked_ability_pair",
)
LINKED_VEHICLE_IMPRINT_VERSION = 2
LINKED_VEHICLE_IMPRINT_HANDLER = "replacement.zone.linked-graveyard-exile.v2"
LINKED_VEHICLE_IMPRINT_CAPABILITY = "zone.entry.linked_vehicle_imprint"
LINKED_VEHICLE_IMPRINT_PAIR = "entry-exiled-vehicle-imprint-copy"
LINKED_VEHICLE_IMPRINT_DEPENDENCIES = (
    LINKED_VEHICLE_IMPRINT_CAPABILITY, "zone.exile.linked_ability_pair", "zone.change.destination_replacement",
)
LINKED_GRAVEYARD_ENTRY_OPERATION = "prepare_linked_graveyard_entry"
LINKED_GRAVEYARD_CHOICES_FIELD = "linked_graveyard_entry_choices"
LINKED_GRAVEYARD_RESULTS_FIELD = "linked_graveyard_entry_results"


def _identity_text(value) -> bool:
    return type(value) is str and bool(value) and value == value.strip()


def _distinct_graveyard_cards(cards, controller) -> bool:
    return (
        type(cards) is tuple
        and all(isinstance(card, GraveyardCopyCard) and (controller is None or card.owner == controller) for card in cards)
        and all(len({getattr(card, field) for card in cards}) == len(cards)
                for field in ("object_id", "incarnation", "ref"))
    )


@dataclass(frozen=True, slots=True)
class LinkedGraveyardEntrySelection:
    component_id: str
    controller: str
    maximum: int
    cards: tuple[GraveyardCopyCard, ...]
    version: int = 1

    def __post_init__(self):
        owner = None if self.version == LINKED_VEHICLE_IMPRINT_VERSION else self.controller
        if (not _identity_text(self.component_id) or not _identity_text(self.controller)
                or type(self.version) is not int or self.version not in {1, LINKED_VEHICLE_IMPRINT_VERSION}
                or type(self.maximum) is not int or not _distinct_graveyard_cards(self.cards, owner)
                or (self.version == LINKED_VEHICLE_IMPRINT_VERSION and self.maximum != 1)
                or not 1 <= len(self.cards) <= self.maximum):
            raise ValueError("Linked entry exiles require a distinct subset of the controller's graveyard")

    def to_dict(self):
        return {"component_id": self.component_id, "controller": self.controller,
                "maximum": self.maximum, "cards": [card.to_dict() for card in self.cards],
                **({"schema_version": self.version} if self.version != 1 else {})}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping):
            raise ValueError("Linked graveyard entry selection requires an object")
        version = value.get("schema_version", 1)
        fields = {"component_id", "controller", "maximum", "cards"}
        if version == LINKED_VEHICLE_IMPRINT_VERSION:
            fields.add("schema_version")
        if set(value) != fields or not isinstance(value["cards"], (list, tuple)):
            raise ValueError("Linked graveyard entry selection has a closed shape")
        return cls(value["component_id"], value["controller"], value["maximum"],
                   tuple(GraveyardCopyCard.from_dict(card) for card in value["cards"]), version)


@dataclass(frozen=True, slots=True)
class LinkedGraveyardEntryOperation:
    controller: str
    component_id: str
    maximum: int
    candidates: tuple[GraveyardCopyCard, ...]
    version: int = 1

    def __post_init__(self):
        owner = None if self.version == LINKED_VEHICLE_IMPRINT_VERSION else self.controller
        if (not _identity_text(self.component_id) or not _identity_text(self.controller)
                or type(self.version) is not int or self.version not in {1, LINKED_VEHICLE_IMPRINT_VERSION}
                or type(self.maximum) is not int or not _distinct_graveyard_cards(self.candidates, owner)
                or (self.version == LINKED_VEHICLE_IMPRINT_VERSION and self.maximum != 1)
                or not 1 <= self.maximum <= len(self.candidates)):
            raise ValueError("Linked graveyard entry requires a bounded public creature subset")

    @property
    def is_vehicle_imprint(self):
        return self.version == LINKED_VEHICLE_IMPRINT_VERSION

    def eligible_cards(self, event):
        if event.entry_scope is None:
            return ()
        allowed = set(event.entry_scope.eligible_zone_choices(card.object_id for card in self.candidates))
        return tuple(card for card in self.candidates if card.object_id in allowed)

    def select(self, event, refs) -> LinkedGraveyardEntrySelection:
        return self._select_refs(self.eligible_cards(event), refs)

    def _select_refs(self, candidates, refs) -> LinkedGraveyardEntrySelection:
        from ..replacement.operations import entry_object_references

        refs = entry_object_references(refs)
        legal = {card.ref: card for card in candidates}
        if any(ref not in legal for ref in refs):
            raise ValueError("Choose only offered graveyard creature cards")
        return LinkedGraveyardEntrySelection(
            self.component_id, self.controller, min(self.maximum, len(legal)),
            tuple(legal[ref] for ref in sorted(refs)), self.version,
        )

    def to_dict(self):
        return {
            "op": LINKED_GRAVEYARD_ENTRY_OPERATION, "schema_version": self.version, "controller": self.controller,
            "component_id": self.component_id, "maximum": self.maximum,
            "candidates": [card.to_dict() for card in self.candidates],
        }

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {
                "op", "schema_version", "controller", "component_id", "maximum", "candidates"}
                or value["op"] != LINKED_GRAVEYARD_ENTRY_OPERATION or type(value["schema_version"]) is not int
                or value["schema_version"] not in {1, LINKED_VEHICLE_IMPRINT_VERSION}
                or not isinstance(value["candidates"], (list, tuple))):
            raise ValueError("Linked graveyard entry operation has a closed shape")
        return cls(value["controller"], value["component_id"], value["maximum"],
                   tuple(GraveyardCopyCard.from_dict(card) for card in value["candidates"]), value["schema_version"])


def linked_graveyard_entry_operation(
    host, *, source, controller: str, component_id: str, version: int = 1,
) -> LinkedGraveyardEntryOperation | None:
    from ..semantic_runtime.entry_copy import _announced_copy_amount

    imprint = version == LINKED_VEHICLE_IMPRINT_VERSION
    if source is None or (not imprint and source.zone != "stack"):
        return None
    maximum = 1 if imprint else _announced_copy_amount(host, source, controller)
    if not maximum:
        return None
    candidates = tuple(card for card in graveyard_copy_candidates(host, reserved=(source.object_id,))
                       if imprint or card.owner == controller)
    if not candidates:
        return None
    return LinkedGraveyardEntryOperation(controller, component_id, min(maximum, len(candidates)), candidates, version)


def current_linked_graveyard_selection(host, selection: LinkedGraveyardEntrySelection) -> None:
    if not isinstance(selection, LinkedGraveyardEntrySelection) or selection.controller not in host.active_seats:
        raise GameRuleError("Linked graveyard entry requires its captured active controller")
    for expected in selection.cards:
        current = host.state.cards.get(expected.object_id)
        if not expected.matches(current) or not _is_graveyard_creature(host, current):
            raise GameRuleError("A chosen graveyard incarnation is no longer eligible")


@dataclass(frozen=True, slots=True)
class PreparedLinkedGraveyardEntry:
    selection: LinkedGraveyardEntrySelection
    exiles: tuple[Any, ...]
    actual_exiled: tuple[ExiledObjectIdentity, ...]
    consumed_selections: int

    @property
    def counters(self) -> int:
        return _entry_counters(self.selection, self.actual_exiled)


def _entry_counters(selection, actual_exiled) -> int:
    return 3 * len(actual_exiled) if selection.version == 1 else 0


def prepare_linked_graveyard_entry(host, selection, *, replacement_selections=()):
    """Preview the same canonical exile moves that entry will commit."""
    from ..semantic_runtime.zone_replacements import capture_zone_change_replacement_snapshot
    from .graveyard_entry_copy import _after_exile_read_view, _prepare_exile_prefix

    current_linked_graveyard_selection(host, selection)
    moves = tuple((card.object_id, "exile") for card in selection.cards)
    snapshot = capture_zone_change_replacement_snapshot(host, moves, error_type=GameRuleError)
    ids = {card.ref: f"{selection.component_id}:exile:{card.ref}" for card in selection.cards}
    plans, consumed = _prepare_exile_prefix(snapshot, ids, replacement_selections)
    exiles = tuple(plans[card.object_id] for card in selection.cards)
    preview = _after_exile_read_view(host, exiles)
    actual = tuple(
        ExiledObjectIdentity(card.object_id, card.ref, card.logical_object_id)
        for card in (preview.state.cards[record.object_id] for record in selection.cards)
        if card.zone == "exile"
    )
    return PreparedLinkedGraveyardEntry(selection, exiles, actual, consumed)


def apply_linked_graveyard_entry_selection(event, payload, scope, operation, objects):
    if (event.kind != "zone.change" or scope is None or event.affected_object is None
            or payload.get("destination") != "battlefield"
            or payload.get("destination_controller") != operation.controller):
        raise ValueError("Linked graveyard choices require the affected battlefield entry")
    selection = operation.select(event, objects)
    existing = _linked_choices(payload)
    _linked_results(payload, existing)
    choices = _validate_choices((*existing, selection))
    reserved = scope.reserve_zone_changes(card.object_id for card in selection.cards)
    payload[LINKED_GRAVEYARD_CHOICES_FIELD] = [choice.to_dict() for choice in choices]
    return reserved


def linked_graveyard_entry_choices(event):
    return _linked_choices(event.payload)


def _linked_choices(payload):
    rows = payload.get(LINKED_GRAVEYARD_CHOICES_FIELD, ())
    if not isinstance(rows, (tuple, list)):
        raise ValueError("Linked entry choices require a sequence")
    return _validate_choices(tuple(LinkedGraveyardEntrySelection.from_dict(row) for row in rows))


def _validate_choices(choices):
    # A resumed payload must preserve both reservations made at selection:
    # each component chooses once and only one component moves any card.
    if len({choice.component_id for choice in choices}) != len(choices):
        raise ValueError("Duplicate linked entry component")
    selected = tuple(card for choice in choices for card in choice.cards)
    if not _distinct_graveyard_cards(selected, None):
        raise ValueError("Linked entry components cannot share a graveyard card")
    return choices


def unprepared_linked_graveyard_entry_choices(event):
    choices = linked_graveyard_entry_choices(event)
    resolved = {row.selection.component_id for row in _linked_results(event.payload, choices)}
    return tuple(choice for choice in choices if choice.component_id not in resolved)


def validate_linked_graveyard_resume(host, batch, effects, selection, *, error_type):
    try:
        if isinstance(selection, Mapping) and "objects" in selection:
            if "effect_id" not in selection:
                raise ValueError("A replacement object choice requires its effect")
            effect = next((effect for effect in effects if effect.effect_id == selection["effect_id"]), None)
            for operation in effect.operations if effect is not None else ():
                if not isinstance(operation, LinkedGraveyardEntryOperation):
                    continue
                # Resume checks the original offer. Application additionally
                # filters out other entrants' reserved movements.
                captured = operation._select_refs(operation.candidates, selection["objects"])
                current_linked_graveyard_selection(host, captured)
        for event in batch.events:
            choices = linked_graveyard_entry_choices(event)
            _linked_results(event.payload, choices)
            for captured in choices:
                current_linked_graveyard_selection(host, captured)
    except (ValueError, GameRuleError) as exc:
        raise error_type(str(exc)) from exc


def materialize_linked_graveyard_entry(event, prepared):
    from dataclasses import replace
    from ..replacement.immutable import thaw_value

    selected = prepared.selection
    if (selected not in unprepared_linked_graveyard_entry_choices(event)
            or selected.controller != event.payload.get("destination_controller")):
        raise ValueError("The prepared exiles must be from this entry's accepted graveyard choice")
    receipt = LinkedGraveyardEntryReceipt(selected, prepared.actual_exiled)
    receipt.require_destinations(_movement_destinations(prepared.exiles))
    payload = thaw_value(event.payload)
    rows = list(payload.get(LINKED_GRAVEYARD_RESULTS_FIELD, ()))
    rows.append(receipt.to_dict())
    payload[LINKED_GRAVEYARD_RESULTS_FIELD] = rows
    return replace(event, payload=payload)


def linked_graveyard_entry_counters(event):
    from ..replacement.operations import CreateAffectedObjectCounter

    if event.payload.get("destination") != "battlefield":
        return ()
    return tuple(
        CreateAffectedObjectCounter("+1/+1", amount,
                                    event.payload["destination_controller"], row.selection.component_id)
        for row in _linked_results(event.payload, linked_graveyard_entry_choices(event))
        if (amount := _entry_counters(row.selection, row.actual_exiled))
    )


@dataclass(frozen=True, slots=True)
class LinkedGraveyardEntryReceipt:
    """One component's direct post-move identities, before live-zone revalidation."""

    selection: LinkedGraveyardEntrySelection
    actual_exiled: tuple[ExiledObjectIdentity, ...]

    def __post_init__(self):
        if not isinstance(self.selection, LinkedGraveyardEntrySelection) or type(self.actual_exiled) is not tuple:
            raise ValueError("Linked entry receipts require a typed selection and immutable exiles")
        selected = {card.object_id: card for card in self.selection.cards}
        seen = set()
        for identity in self.actual_exiled:
            if (not isinstance(identity, ExiledObjectIdentity) or identity.object_id in seen
                    or identity.object_id not in selected
                    or identity != _direct_exile(selected[identity.object_id])):
                raise ValueError("Linked entry results must use the selected actual exiles")
            seen.add(identity.object_id)

    def to_dict(self):
        return {"component_id": self.selection.component_id,
                "actual_exiled": [identity.to_dict() for identity in self.actual_exiled]}

    def require_destinations(self, destinations: Mapping[str, str]) -> None:
        selected = {card.object_id for card in self.selection.cards}
        if not selected.issubset(destinations):
            raise ValueError("A linked entry is missing a movement plan")
        expected = {object_id for object_id in selected if destinations[object_id] == "exile"}
        if {card.object_id for card in self.actual_exiled} != expected:
            raise ValueError("Linked entry results must use the selected actual exiles")


def _movement_destinations(exiles) -> dict[str, str]:
    # An absent plan isn't a redirection. The parent can also contain plans
    # for unrelated graveyard-copy effects, so match by object, not index.
    destinations = {}
    for plan in exiles:
        if plan.object_id in destinations:
            raise ValueError("A linked entry cannot repeat a movement plan")
        destinations[plan.object_id] = plan.destination
    return destinations


def _direct_exile(card: GraveyardCopyCard) -> ExiledObjectIdentity:
    # The preview advances CardInstance.zone_change_counter once. A later
    # re-exile of this same physical card is not the recorded movement.
    object_id, separator, counter = card.incarnation.rpartition("@")
    if (not separator or object_id != card.object_id or not counter.isascii()
            or not counter.isdecimal() or str(int(counter)) != counter):
        raise ValueError("Linked entry requires a graveyard object incarnation")
    return ExiledObjectIdentity(object_id, card.ref, f"{object_id}@{int(counter) + 1}")


def _linked_results(payload, selections) -> tuple[LinkedGraveyardEntryReceipt, ...]:
    """Decode even partial resumptions before consuming or counting any row."""
    choices = {choice.component_id: choice for choice in selections}
    results = payload.get(LINKED_GRAVEYARD_RESULTS_FIELD, ())
    if not isinstance(results, (list, tuple)):
        raise ValueError("Linked entry results require a sequence")
    receipts = []
    seen = set()
    for row in results:
        if (not isinstance(row, Mapping) or set(row) != {"component_id", "actual_exiled"}
                or not _identity_text(row["component_id"]) or row["component_id"] not in choices
                or row["component_id"] in seen or not isinstance(row["actual_exiled"], (tuple, list))):
            raise ValueError("A linked entry result requires its distinct captured component")
        choice = choices[row["component_id"]]
        actual = tuple(ExiledObjectIdentity.from_dict(identity) for identity in row["actual_exiled"])
        seen.add(row["component_id"])
        receipts.append(LinkedGraveyardEntryReceipt(choice, actual))
    return tuple(receipts)


def linked_graveyard_entry_receipts(event, exiles) -> tuple[LinkedGraveyardEntryReceipt, ...]:
    """Require every selected component and only its actual exile destinations."""
    choices = linked_graveyard_entry_choices(event)
    receipts = _linked_results(event.payload, choices)
    if len(receipts) != len(choices):
        raise ValueError("A linked entry is missing its actual exile result")
    if receipts:
        destinations = _movement_destinations(exiles)
        for receipt in receipts:
            receipt.require_destinations(destinations)
    return receipts


def linked_graveyard_entry_actual_exiles(event, exiles, *, version=None):
    return tuple(identity for receipt in linked_graveyard_entry_receipts(event, exiles)
                 if version is None or receipt.selection.version == version
                 for identity in receipt.actual_exiled)


LINKED_GRAVEYARD_ENTRY_SOURCE_FIELD = "linked_graveyard_entry_source"


def linked_graveyard_entry_scope(card):
    from ..replacement.face_status_copy import current_copy_history
    from ..replacement.immutable import immutable_fingerprint

    history = current_copy_history(card)
    expiry = history.ordered[-1][0].value if history.ordered else None
    return {"expiry": expiry, "form": immutable_fingerprint(history.effective.to_dict())}


def has_linked_graveyard_entry_source(card) -> bool:
    saved = card.annotations.get(LINKED_GRAVEYARD_ENTRY_SOURCE_FIELD)
    return saved is not None and saved == linked_graveyard_entry_scope(card)
