from __future__ import annotations

"""Read-only target identity snapshots shared by proposal and revalidation."""

from dataclasses import dataclass
from typing import Any, Callable, Iterable, Iterator, Mapping, Protocol, TYPE_CHECKING

from ..characteristic_read_frames import characteristic_read_frame
from ..errors import GameRuleError
if TYPE_CHECKING:
    from ..model import CardInstance, StackItem


class TargetIdentityQuery(Protocol):
    state: Any

    def _effective_card_data(self, card: Any) -> Mapping[str, Any]: ...


class ObjectIdentityQuery(Protocol):
    state: Any

    def _require_seat(self, seat: str) -> None: ...

    def display_name(self, object_id: str) -> str: ...


def card_ref_index(cards: Iterable[CardInstance]) -> dict[str, list[CardInstance]]:
    refs: dict[str, list[CardInstance]] = {}
    for card in cards:
        refs.setdefault(card.ref.casefold(), []).append(card)
    return refs


def is_face_down_exile(card: CardInstance) -> bool:
    """CR 406.3a applies even to a player allowed to inspect the front."""
    return card.zone == "exile" and card.face_down


class MissingObjectError(GameRuleError):
    """No matching object survived the zone and access filters."""


def resolve_object(
    host: ObjectIdentityQuery,
    seat: str,
    value: str,
    *,
    zones: Iterable[str] | None = None,
    controlled_only: bool = False,
    owned_only: bool = False,
    indexed_refs: Mapping[str, list[CardInstance]] | None = None,
) -> Any:
    """Resolve explicit identities before evaluating the fallback name query."""
    host._require_seat(seat)
    zone_filter = set(zones) if zones is not None else None
    if value in host.state.cards:
        candidates = [host.state.cards[value]]
    else:
        normalized = value.casefold().strip()
        candidates = indexed_refs.get(normalized, []) if indexed_refs is not None else [
            card for card in host.state.cards.values()
            if card.ref.casefold() == normalized
        ]
        if not candidates:
            from ..zone_object_state import face_down_exile_viewers

            with characteristic_read_frame(host):
                candidates = [
                    card for card in host.state.cards.values()
                    if (not is_face_down_exile(card)
                        or seat in face_down_exile_viewers(host.state, card))
                    and (card.printed_name.casefold() == normalized
                         or host.display_name(card.object_id).casefold() == normalized)
                ]
    filtered = [
        card for card in candidates
        if card.zone != "outside"
        and (zone_filter is None or card.zone in zone_filter)
        and (not controlled_only or card.controller == seat)
        and (not owned_only or card.owner == seat)
    ]
    if not filtered:
        raise MissingObjectError(f"Could not find {value!r} for {seat} in requested zones")
    if len(filtered) > 1:
        options = ", ".join(f"{card.ref}:{card.zone}" for card in filtered)
        raise GameRuleError(f"Ambiguous object {value!r}; use a ref: {options}")
    return filtered[0]


def stack_target_owner(item: StackItem, card: CardInstance | None) -> str:
    """CR 112.2. Control changes never transfer ownership of a spell copy."""
    if card is not None:
        return card.owner
    if item.kind == "spell_copy":
        from ..control_effects import _stack_control_history

        return _stack_control_history(item).default_controller
    return item.controller


def target_snapshot(host: TargetIdentityQuery, ref: str) -> dict[str, Any]:
    if ref in host.state.players:
        return {
            "ref": ref,
            "category": "player",
            "controller": ref,
            "owner": ref,
            "colors": [],
            "mana_value": 0,
            "type_line": "Player",
        }
    item = next(
        (candidate for candidate in host.state.stack if candidate.ref == ref),
        None,
    )
    if item is not None:
        card = host.state.cards.get(item.card_object_id or "")
        data = host._effective_card_data(card) if card else {}
        return {
            "ref": ref,
            "stack_id": item.stack_id,
            "category": (
                "spell" if item.kind in {"spell", "spell_copy"} else "ability"
            ),
            "controller": item.controller,
            "owner": stack_target_owner(item, card),
            "colors": list(data.get("colors", [])),
            "mana_value": float(
                data.get("mana_value", data.get("cmc", 0)) or 0
            ),
            "type_line": str(data.get("type_line") or ""),
        }
    card = next(
        (
            candidate
            for candidate in host.state.cards.values()
            if candidate.ref == ref
        ),
        None,
    )
    if card is None:
        return {"ref": ref}
    data = {} if is_face_down_exile(card) else host._effective_card_data(card)
    return {
        "ref": ref,
        "object_id": card.object_id,
        "zone_change_counter": card.zone_change_counter,
        "zone": card.zone,
        "category": ("emblem" if card.object_kind == "emblem" else
                     "permanent" if card.zone == "battlefield" else "card"),
        "controller": card.controller,
        "owner": card.owner,
        "colors": list(data.get("colors", [])),
        "mana_value": float(data.get("mana_value", data.get("cmc", 0)) or 0),
        "type_line": str(data.get("type_line") or ""),
    }


def target_snapshot_consistent(host: TargetIdentityQuery, ref: str, snapshot: Mapping[str, Any]) -> bool:
    """Separate corrupt identity records from well-formed departed objects."""
    if not isinstance(snapshot, Mapping) or snapshot.get("ref", ref) != ref:
        return False
    category = snapshot.get("category")
    player = ref in getattr(host.state, "players", ())
    if category == "player":
        return (player and snapshot.get("controller", ref) == ref
                and not any(key in snapshot for key in ("stack_id", "object_id", "zone_change_counter")))
    if "stack_id" in snapshot:
        key = snapshot["stack_id"]
        return (not player and category in (None, "spell", "ability")
                and "object_id" not in snapshot and "zone_change_counter" not in snapshot
                and type(key) is str and bool(key)
                and all(item.ref == ref for item in host.state.stack if item.stack_id == key))
    if "object_id" in snapshot or "zone_change_counter" in snapshot:
        key = snapshot.get("object_id")
        counter = snapshot.get("zone_change_counter", 0)  # pre-incarnation records
        if (player or category in ("spell", "ability") or type(key) is not str or not key
                or type(counter) is not int or counter < 0):
            return False
        card = host.state.cards.get(key)
        return card is None or (card.ref == ref and ("zone_change_counter" not in snapshot or counter <= card.zone_change_counter))
    return category is None or (not player and category not in ("spell", "ability"))


def target_identity_matches_snapshot(
    host: TargetIdentityQuery,
    ref: str,
    snapshot: Mapping[str, Any],
) -> bool:
    """Return whether ``ref`` is still the originally selected object."""

    if not target_snapshot_consistent(host, ref, snapshot):
        return False
    if "stack_id" in snapshot:
        return _selected_stack_item(host, ref, snapshot) is not None
    if "zone_change_counter" not in snapshot:
        # Historical v3 selections predate incarnation tracking.
        return True
    return _selected_card(host, ref, snapshot) is not None


def _selected_stack_item(host: TargetIdentityQuery, ref: str, snapshot: Mapping[str, Any]) -> StackItem | None:
    identity = snapshot.get("stack_id")
    if type(identity) is not str or not identity:
        return None
    return next((item for item in host.state.stack if item.ref == ref and item.stack_id == identity), None)


def _selected_card(host: TargetIdentityQuery, ref: str, snapshot: Mapping[str, Any]) -> CardInstance | None:
    key = snapshot.get("object_id")
    incarnation = snapshot.get("zone_change_counter")
    if type(key) is not str or not key or type(incarnation) is not int or incarnation < 0:
        return None
    card = host.state.cards.get(key)
    if card is None or card.ref != ref or card.zone_change_counter != incarnation:
        return None
    return card


@dataclass(frozen=True, slots=True)
class TargetSlotQuery:
    """One read of the selected slots after any committed retarget (CR 115.9)."""

    refs: tuple[str, ...]
    snapshots: Mapping[str, Any]

    @classmethod
    def for_item(cls, item: StackItem) -> TargetSlotQuery:
        refs = item.targets
        # Count-only callers can provide the announced slots without identity data.
        context = getattr(item, "context", {})
        groups = context.get("target_groups")
        if context.get("targets_revalidated") is True and groups:
            from collections import Counter

            # Revalidation masks slots in place. Dropping an unreadable group
            # could turn two selected subjects into a false "only" match.
            if not isinstance(groups, Mapping) or any(
                not isinstance(group, (list, tuple)) for group in groups.values()
            ):
                raise GameRuleError("Invalid announced target groups")
            announced = [ref for group in groups.values() for ref in group]
            if len(announced) != len(refs) or any(
                type(ref) is not str or not ref for ref in announced
            ):
                raise GameRuleError("Invalid announced target slots")
            # Saved maps can reorder groups. Compare visible multiplicities
            # without relying on dictionary order or discarding repetitions.
            visible = [ref for ref in refs if ref is not None]
            if any(type(ref) is not str for ref in visible) or Counter(visible) - Counter(announced):
                raise GameRuleError("Revalidated targets disagree with the announcement")
            refs = announced
        snapshots = context.get("target_snapshots")
        return cls(
            tuple(refs),
            snapshots if isinstance(snapshots, Mapping) else {},
        )

    @staticmethod
    def sole_announced_ref(refs: object) -> str | None:
        """Count distinct selections before testing current presence (CR 115.9c)."""
        if not isinstance(refs, (list, tuple)) or not refs:
            return None
        first = refs[0]
        if type(first) is not str or not first:
            return None
        return first if all(type(ref) is str and ref == first for ref in refs) else None

    @property
    def count(self) -> int:
        """CR 115.9a counts repeated selections separately, even after departure."""
        return len(self.refs)

    def current(
        self, host: TargetIdentityQuery, *, only: bool = False,
    ) -> Iterator[str | CardInstance | StackItem]:
        """CR 115.9b-c. Never check inner legality or consult last known characteristics."""
        refs = self.refs
        if only:
            # A committed selection maps each canonical ref to one incarnation.
            sole = self.sole_announced_ref(refs)
            if sole is None:
                return
            refs = (sole,)
        for ref in refs:
            if type(ref) is not str:
                continue
            snapshot = self.snapshots.get(ref)
            if not target_snapshot_consistent(host, ref, snapshot) or snapshot.get("ref") != ref:
                continue
            category = snapshot.get("category")
            if category == "player":
                if ref in host.state.active_seats():
                    yield ref
                continue
            if category in ("spell", "ability"):
                target = _selected_stack_item(host, ref, snapshot)
                if target is not None:
                    yield target
                continue
            zone = snapshot.get("zone")
            if category == "permanent":
                if zone != "battlefield":
                    continue
            elif category != "card" or zone not in ("graveyard", "exile", "command"):
                continue
            card = _selected_card(host, ref, snapshot)
            if (card is not None and card.object_kind != "emblem"
                    and card.zone == zone and not card.phased_out
                    and not is_face_down_exile(card)):
                yield card

    def matches_only(
        self, host: TargetIdentityQuery, predicate: Callable[[str | CardInstance | StackItem], bool],
    ) -> bool:
        """Check the sole subject's current characteristics, if it still exists."""
        return any(predicate(subject) for subject in self.current(host, only=True))

    def players_and_permanents(
        self, host: TargetIdentityQuery,
    ) -> Iterator[str | CardInstance]:
        """Keep the existing native predicate domain closed."""
        from ..model import CardInstance

        for subject in self.current(host):
            if isinstance(subject, str) or (
                isinstance(subject, CardInstance) and subject.zone == "battlefield"
            ):
                yield subject


def current_spell_target_subjects(
    host: TargetIdentityQuery, item: StackItem,
) -> Iterator[str | CardInstance]:
    """Compatibility entry point for existing player and permanent readers."""
    yield from TargetSlotQuery.for_item(item).players_and_permanents(host)


__all__ = [
    "TargetSlotQuery", "current_spell_target_subjects", "resolve_object",
    "stack_target_owner", "target_identity_matches_snapshot", "target_snapshot",
]
