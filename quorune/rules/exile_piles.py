"""Reusable face-down exile pile, provenance, random selection, and reveal owner (CR 406.3b, 406.4, 406.5).

Generalizes exile pile tracking beyond card-specific helpers such as
``quorune.rules.hostile_negotiations`` without modifying engine, projection,
or targeting modules directly.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
import hashlib
import json
import random
from typing import Any

from ..errors import GameRuleError
from ..linked_exile_return_model import ExiledObjectIdentity


EXILE_PILE_SCHEMA_VERSION = 1
EXILE_PILE_RNG_SCHEMA_VERSION = 1
EXILE_PILE_TAG_ANNOTATION = "exile_pile_tag_v1"
PENDING_POST_PAYMENT_REVEAL_ANNOTATION = "exile_pending_reveal_v1"
EXILE_PILE_RANDOM_NAMESPACE = "exile-pile-random-selection"
VALID_PILE_SELECTION_MODES = frozenset({"pile", "random_from_pile"})


class ExilePileError(GameRuleError):
    """A face-down exile pile, selection, RNG, or reveal operation is invalid."""


class ExileProvenanceKind(str, Enum):
    """Distinguishes why a card belongs to an exile pile (CR 406.3b, 406.4, 406.5)."""

    FACE_DOWN_PILE = "face_down_pile"
    RETURN_INSTRUCTION = "return_instruction"
    OWN_ABILITY = "own_ability"
    LINKED_EXILE = "linked_exile"
    QUALITY_CAST_POOL = "quality_cast_pool"


def _require_non_empty_str(value: Any, label: str, *, exact_strip: bool = False) -> str:
    if type(value) is not str or not value:
        raise ExilePileError(f"{label} must be a non-empty string")
    if exact_strip and (not value.strip() or value != value.strip()):
        raise ExilePileError(f"{label} must not have leading or trailing whitespace")
    return value


def _require_unique_seats(viewers: Sequence[str], label: str) -> tuple[str, ...]:
    if not isinstance(viewers, (list, tuple)) or not viewers:
        raise ExilePileError(f"{label} must be a non-empty sequence of seats")
    items = tuple(_require_non_empty_str(v, f"{label} entry", exact_strip=True) for v in viewers)
    if len(set(items)) != len(items):
        raise ExilePileError(f"{label} must contain unique seats")
    return items


def _is_active_seat(state: Any, seat: Any) -> bool:
    if type(seat) is not str or not seat:
        return False
    players = getattr(state, "players", None)
    if not isinstance(players, Mapping):
        return False
    player = players.get(seat)
    return bool(player is not None and getattr(player, "in_game", False) is True)


def _face_down_viewers(state: Any, card: Any) -> frozenset[str]:
    from ..zone_object_state import face_down_exile_viewers

    return face_down_exile_viewers(state, card)


def _reveal_exiled_card(card: Any, *, viewers: Sequence[str]) -> bool:
    from ..zone_object_state import reveal_exiled_card

    return reveal_exiled_card(card, viewers=viewers)


def _current_exile_identity(card: Any) -> ExiledObjectIdentity:
    return ExiledObjectIdentity(card.object_id, card.ref, card.logical_object_id)


def _require_live_exile_card(card: Any, label: str = "card") -> None:
    if (
        card is None
        or getattr(card, "zone", None) != "exile"
        or getattr(card, "object_kind", None) != "card"
        or getattr(card, "is_token", False)
        or getattr(card, "is_spell_copy", False)
    ):
        raise ExilePileError(f"Exile pile operation requires a live physical card in exile ({label})")


@dataclass(frozen=True, slots=True)
class ExilePileKey:
    """Identity tag for one logical exile pile (CR 406.4 / CR 406.5)."""

    source_object_id: str
    source_logical_object_id: str
    pile_id: str
    provenance_kind: ExileProvenanceKind
    owner: str | None = None
    instruction_id: str | None = None

    def __post_init__(self) -> None:
        _require_non_empty_str(self.source_object_id, "source_object_id")
        _require_non_empty_str(self.source_logical_object_id, "source_logical_object_id")
        _require_non_empty_str(self.pile_id, "pile_id", exact_strip=True)
        if not isinstance(self.provenance_kind, ExileProvenanceKind):
            raise ExilePileError("provenance_kind must be an ExileProvenanceKind")
        if self.owner is not None:
            _require_non_empty_str(self.owner, "owner", exact_strip=True)
        if self.instruction_id is not None:
            _require_non_empty_str(self.instruction_id, "instruction_id", exact_strip=True)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_object_id": self.source_object_id,
            "source_logical_object_id": self.source_logical_object_id,
            "pile_id": self.pile_id,
            "provenance_kind": self.provenance_kind.value,
            "owner": self.owner,
            "instruction_id": self.instruction_id,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> ExilePileKey:
        expected = {
            "source_object_id",
            "source_logical_object_id",
            "pile_id",
            "provenance_kind",
            "owner",
            "instruction_id",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ExilePileError("Exile pile key payload is malformed")
        try:
            kind = ExileProvenanceKind(value["provenance_kind"])
        except (TypeError, ValueError) as exc:
            raise ExilePileError("Unknown exile pile provenance kind") from exc
        return cls(
            source_object_id=value["source_object_id"],
            source_logical_object_id=value["source_logical_object_id"],
            pile_id=value["pile_id"],
            provenance_kind=kind,
            owner=value["owner"],
            instruction_id=value["instruction_id"],
        )


@dataclass(frozen=True, slots=True)
class ExilePileMembership:
    """Incarnation-scoped membership record stored on an exiled card."""

    pile: ExilePileKey
    exile_identity: ExiledObjectIdentity
    zone_timestamp: int
    pile_position: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.pile, ExilePileKey):
            raise ExilePileError("pile must be an ExilePileKey")
        if not isinstance(self.exile_identity, ExiledObjectIdentity):
            raise ExilePileError("exile_identity must be an ExiledObjectIdentity")
        if type(self.zone_timestamp) is not int or self.zone_timestamp < 0:
            raise ExilePileError("zone_timestamp must be a non-negative integer")
        if self.pile_position is not None and (
            type(self.pile_position) is not int or self.pile_position < 0
        ):
            raise ExilePileError("pile_position must be None or a non-negative integer")

    def matches_card(self, card: Any) -> bool:
        return bool(
            self.exile_identity.matches_exiled_card(card)
            and card.zone_timestamp == self.zone_timestamp
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": EXILE_PILE_SCHEMA_VERSION,
            "pile": self.pile.to_dict(),
            "exile_identity": self.exile_identity.to_dict(),
            "zone_timestamp": self.zone_timestamp,
            "pile_position": self.pile_position,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> ExilePileMembership:
        expected = {
            "schema_version",
            "pile",
            "exile_identity",
            "zone_timestamp",
            "pile_position",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ExilePileError("Exile pile membership payload is malformed")
        if type(value["schema_version"]) is not int or value["schema_version"] != EXILE_PILE_SCHEMA_VERSION:
            raise ExilePileError("Unsupported exile pile membership schema version")
        try:
            identity = ExiledObjectIdentity.from_dict(value["exile_identity"])
        except (TypeError, ValueError) as exc:
            raise ExilePileError(str(exc)) from exc
        return cls(
            pile=ExilePileKey.from_dict(value["pile"]),
            exile_identity=identity,
            zone_timestamp=value["zone_timestamp"],
            pile_position=value["pile_position"],
        )


@dataclass(frozen=True, slots=True)
class ExilePilePartition:
    """Partition of one pile's live exiled members into face-down and face-up."""

    pile: ExilePileKey
    face_down: tuple[ExiledObjectIdentity, ...]
    face_up: tuple[ExiledObjectIdentity, ...]

    @property
    def all_members(self) -> tuple[ExiledObjectIdentity, ...]:
        return self.face_down + self.face_up

    @property
    def total_count(self) -> int:
        return len(self.face_down) + len(self.face_up)

    @property
    def is_empty(self) -> bool:
        return self.total_count == 0


@dataclass(frozen=True, slots=True)
class ExilePileView:
    """Viewer-scoped projection of an exile pile; leaks no hidden face-down identities."""

    pile: ExilePileKey
    face_down_count: int
    face_up_members: tuple[ExiledObjectIdentity, ...]
    visible_face_down_members: tuple[ExiledObjectIdentity, ...]
    hidden_face_down_count: int

    def __post_init__(self) -> None:
        if (
            type(self.face_down_count) is not int
            or self.face_down_count < 0
            or type(self.hidden_face_down_count) is not int
            or self.hidden_face_down_count < 0
            or len(self.visible_face_down_members) + self.hidden_face_down_count
            != self.face_down_count
        ):
            raise ExilePileError("Exile pile view counts are inconsistent")

    def to_dict(self) -> dict[str, Any]:
        return {
            "pile": self.pile.to_dict(),
            "face_down_count": self.face_down_count,
            "hidden_face_down_count": self.hidden_face_down_count,
            "face_up_members": [m.to_dict() for m in self.face_up_members],
            "visible_face_down_members": [m.to_dict() for m in self.visible_face_down_members],
        }


@dataclass(frozen=True, slots=True)
class ExilePileChoiceRequest:
    """Privacy-safe pile-level choice request (CR 406.4)."""

    pile: ExilePileKey
    chooser: str
    selection_mode: str
    count: int
    face_down_count: int
    face_up_count: int
    prompt: str

    def __post_init__(self) -> None:
        _require_non_empty_str(self.chooser, "chooser", exact_strip=True)
        if self.selection_mode not in VALID_PILE_SELECTION_MODES:
            raise ExilePileError(f"Unsupported pile selection mode: {self.selection_mode!r}")
        if type(self.count) is not int or self.count < 1:
            raise ExilePileError("Choice count must be a positive integer")
        if type(self.face_down_count) is not int or self.face_down_count < 0:
            raise ExilePileError("face_down_count must be a non-negative integer")
        if type(self.face_up_count) is not int or self.face_up_count < 0:
            raise ExilePileError("face_up_count must be a non-negative integer")
        _require_non_empty_str(self.prompt, "prompt")

    def public_context(self) -> dict[str, Any]:
        """Public choice payload containing counts and pile tags only — never hidden refs."""
        return {
            "pile_id": self.pile.pile_id,
            "source_object_id": self.pile.source_object_id,
            "provenance_kind": self.pile.provenance_kind.value,
            "selection_mode": self.selection_mode,
            "count": self.count,
            "face_down_count": self.face_down_count,
            "face_up_count": self.face_up_count,
        }


@dataclass(frozen=True, slots=True)
class ExilePileRngState:
    """Explicit JSON-serializable RNG state for deterministic replayable pile selection."""

    schema_version: int
    version: int
    state: tuple[int, ...]
    gauss_next: float | None = None

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != EXILE_PILE_RNG_SCHEMA_VERSION:
            raise ExilePileError("Unsupported exile pile RNG schema version")
        if type(self.version) is not int or self.version != 3:
            raise ExilePileError("Exile pile RNG state version must be 3 (Mersenne Twister)")
        if (
            not isinstance(self.state, tuple)
            or len(self.state) != 625
            or any(type(v) is not int for v in self.state)
        ):
            raise ExilePileError("Exile pile RNG internal state must be a 625-int tuple")
        if self.gauss_next is not None and type(self.gauss_next) is not float:
            raise ExilePileError("gauss_next must be None or float")

    @classmethod
    def from_seed(
        cls,
        seed: Any,
        *,
        instruction_key: str,
        seat: str,
        namespace: str = EXILE_PILE_RANDOM_NAMESPACE,
    ) -> ExilePileRngState:
        _require_non_empty_str(instruction_key, "instruction_key")
        _require_non_empty_str(seat, "seat", exact_strip=True)
        _require_non_empty_str(namespace, "namespace", exact_strip=True)
        rng = random.Random(f"{seed}|{instruction_key}|{namespace}|{seat}")
        return cls.from_random(rng)

    @classmethod
    def from_random(cls, rng: random.Random) -> ExilePileRngState:
        if not isinstance(rng, random.Random):
            raise ExilePileError("Expected a random.Random instance")
        version, internal_state, gauss_next = rng.getstate()
        return cls(
            schema_version=EXILE_PILE_RNG_SCHEMA_VERSION,
            version=version,
            state=tuple(internal_state),
            gauss_next=gauss_next,
        )

    def to_random(self) -> random.Random:
        rng = random.Random()
        rng.setstate((self.version, self.state, self.gauss_next))
        return rng

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "version": self.version,
            "state": list(self.state),
            "gauss_next": self.gauss_next,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> ExilePileRngState:
        expected = {"schema_version", "version", "state", "gauss_next"}
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ExilePileError("Exile pile RNG state payload is malformed")
        raw_state = value["state"]
        if not isinstance(raw_state, (list, tuple)):
            raise ExilePileError("Exile pile RNG state array is malformed")
        return cls(
            schema_version=value["schema_version"],
            version=value["version"],
            state=tuple(raw_state),
            gauss_next=value["gauss_next"],
        )

    def digest(self) -> str:
        payload = json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()


@dataclass(frozen=True, slots=True)
class ExilePileRandomReceipt:
    """Server-side replay receipt for random selection within an exile pile."""

    schema_version: int
    pile: ExilePileKey
    instruction_key: str
    actor: str
    count: int
    selected: tuple[ExiledObjectIdentity, ...]
    pre_rng_state_digest: str
    post_rng_state_digest: str
    pool_size: int

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != EXILE_PILE_SCHEMA_VERSION:
            raise ExilePileError("Unsupported random receipt schema version")
        if not isinstance(self.pile, ExilePileKey):
            raise ExilePileError("pile must be an ExilePileKey")
        _require_non_empty_str(self.instruction_key, "instruction_key")
        _require_non_empty_str(self.actor, "actor", exact_strip=True)
        if type(self.count) is not int or self.count < 1:
            raise ExilePileError("count must be a positive integer")
        if type(self.pool_size) is not int or self.pool_size < self.count:
            raise ExilePileError("pool_size must be an integer >= count")
        if not isinstance(self.selected, tuple) or len(self.selected) != self.count:
            raise ExilePileError("selected length must equal count")
        if any(not isinstance(item, ExiledObjectIdentity) for item in self.selected):
            raise ExilePileError("selected entries must be ExiledObjectIdentity")
        if len({item.object_id for item in self.selected}) != len(self.selected):
            raise ExilePileError("selected identities must be unique")
        _require_non_empty_str(self.pre_rng_state_digest, "pre_rng_state_digest")
        _require_non_empty_str(self.post_rng_state_digest, "post_rng_state_digest")

    def public_summary(self) -> dict[str, Any]:
        """Privacy-safe public event summary (no seed, RNG state, pool, or hidden card IDs)."""
        return {
            "pile_id": self.pile.pile_id,
            "source_object_id": self.pile.source_object_id,
            "actor": self.actor,
            "count": self.count,
            "pool_size": self.pool_size,
            "pre_rng_state_digest": self.pre_rng_state_digest,
            "post_rng_state_digest": self.post_rng_state_digest,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "pile": self.pile.to_dict(),
            "instruction_key": self.instruction_key,
            "actor": self.actor,
            "count": self.count,
            "selected": [item.to_dict() for item in self.selected],
            "pre_rng_state_digest": self.pre_rng_state_digest,
            "post_rng_state_digest": self.post_rng_state_digest,
            "pool_size": self.pool_size,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> ExilePileRandomReceipt:
        expected = {
            "schema_version",
            "pile",
            "instruction_key",
            "actor",
            "count",
            "selected",
            "pre_rng_state_digest",
            "post_rng_state_digest",
            "pool_size",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ExilePileError("Exile pile random receipt payload is malformed")
        raw_selected = value["selected"]
        if not isinstance(raw_selected, (list, tuple)):
            raise ExilePileError("selected must be an array")
        try:
            selected = tuple(ExiledObjectIdentity.from_dict(item) for item in raw_selected)
        except (TypeError, ValueError) as exc:
            raise ExilePileError(str(exc)) from exc
        return cls(
            schema_version=value["schema_version"],
            pile=ExilePileKey.from_dict(value["pile"]),
            instruction_key=value["instruction_key"],
            actor=value["actor"],
            count=value["count"],
            selected=selected,
            pre_rng_state_digest=value["pre_rng_state_digest"],
            post_rng_state_digest=value["post_rng_state_digest"],
            pool_size=value["pool_size"],
        )


@dataclass(frozen=True, slots=True)
class PendingPostPaymentReveal:
    """Marker deferring face-up reveal of an exiled card until cost payment completes (CR 406.4)."""

    exile_identity: ExiledObjectIdentity
    zone_timestamp: int
    payment_token: str
    action_id: str
    viewers: tuple[str, ...]
    pile: ExilePileKey | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.exile_identity, ExiledObjectIdentity):
            raise ExilePileError("exile_identity must be an ExiledObjectIdentity")
        if type(self.zone_timestamp) is not int or self.zone_timestamp < 0:
            raise ExilePileError("zone_timestamp must be a non-negative integer")
        _require_non_empty_str(self.payment_token, "payment_token", exact_strip=True)
        _require_non_empty_str(self.action_id, "action_id", exact_strip=True)
        _require_unique_seats(self.viewers, "viewers")
        if self.pile is not None and not isinstance(self.pile, ExilePileKey):
            raise ExilePileError("pile must be None or an ExilePileKey")

    def matches_card(self, card: Any) -> bool:
        return bool(
            self.exile_identity.matches_exiled_card(card)
            and card.zone_timestamp == self.zone_timestamp
            and getattr(card, "face_down", False) is True
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": EXILE_PILE_SCHEMA_VERSION,
            "exile_identity": self.exile_identity.to_dict(),
            "zone_timestamp": self.zone_timestamp,
            "payment_token": self.payment_token,
            "action_id": self.action_id,
            "viewers": list(self.viewers),
            "pile": self.pile.to_dict() if self.pile is not None else None,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> PendingPostPaymentReveal:
        expected = {
            "schema_version",
            "exile_identity",
            "zone_timestamp",
            "payment_token",
            "action_id",
            "viewers",
            "pile",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ExilePileError("Pending post-payment reveal payload is malformed")
        if type(value["schema_version"]) is not int or value["schema_version"] != EXILE_PILE_SCHEMA_VERSION:
            raise ExilePileError("Unsupported pending post-payment reveal schema version")
        try:
            identity = ExiledObjectIdentity.from_dict(value["exile_identity"])
        except (TypeError, ValueError) as exc:
            raise ExilePileError(str(exc)) from exc
        raw_viewers = value["viewers"]
        if not isinstance(raw_viewers, (list, tuple)):
            raise ExilePileError("viewers must be an array")
        pile_raw = value["pile"]
        return cls(
            exile_identity=identity,
            zone_timestamp=value["zone_timestamp"],
            payment_token=value["payment_token"],
            action_id=value["action_id"],
            viewers=tuple(raw_viewers),
            pile=ExilePileKey.from_dict(pile_raw) if pile_raw is not None else None,
        )


@dataclass(frozen=True, slots=True)
class QualityConstrainedCastResult:
    """Result of checking a CR 406.3b quality-constrained cast from face-down exile."""

    allowed: bool
    exile_identity: ExiledObjectIdentity
    viewer: str
    required_qualities: dict[str, Any]
    matched_qualities: dict[str, Any] | None
    reason: str


def _stored_memberships(card: Any) -> tuple[ExilePileMembership, ...]:
    raw = card.annotations.get(EXILE_PILE_TAG_ANNOTATION, [])
    if not isinstance(raw, list):
        raise ExilePileError("Exile pile tag annotation must be a list")
    memberships = tuple(ExilePileMembership.from_dict(entry) for entry in raw)
    for entry in memberships:
        if entry.exile_identity.object_id != card.object_id or entry.exile_identity.ref != card.ref:
            raise ExilePileError("Exile pile tag belongs to a different physical card")
    return memberships


def card_exile_pile_memberships(card: Any) -> tuple[ExilePileMembership, ...]:
    """Return only exile pile memberships that still match this card's live exile incarnation."""
    if card is None or getattr(card, "zone", None) != "exile":
        return ()
    return tuple(m for m in _stored_memberships(card) if m.matches_card(card))


def tag_card_for_exile_pile(
    card: Any,
    *,
    pile: ExilePileKey,
    pile_position: int | None = None,
) -> ExilePileMembership:
    """Attach an incarnation-scoped pile identity tag to one exiled card."""
    _require_live_exile_card(card)
    if not isinstance(pile, ExilePileKey):
        raise ExilePileError("pile must be an ExilePileKey")
    membership = ExilePileMembership(
        pile=pile,
        exile_identity=_current_exile_identity(card),
        zone_timestamp=card.zone_timestamp,
        pile_position=pile_position,
    )
    retained = list(card_exile_pile_memberships(card))
    for existing in retained:
        if existing.pile == pile:
            if existing.pile_position != pile_position:
                raise ExilePileError("Card is already tagged in this pile with a different position")
            return existing
    retained.append(membership)
    card.annotations[EXILE_PILE_TAG_ANNOTATION] = [m.to_dict() for m in retained]
    return membership


def tag_exile_pile_batch(
    cards: Sequence[Any],
    *,
    pile: ExilePileKey,
    assign_positions: bool = True,
) -> tuple[ExilePileMembership, ...]:
    """Atomically validate and tag a batch of exiled cards into one pile."""
    batch = tuple(cards)
    if not batch:
        return ()
    if not isinstance(pile, ExilePileKey):
        raise ExilePileError("pile must be an ExilePileKey")
    if type(assign_positions) is not bool:
        raise ExilePileError("assign_positions must be a bool")

    seen_ids: set[str] = set()
    staged: list[tuple[Any, list[dict[str, Any]], ExilePileMembership]] = []
    for idx, card in enumerate(batch):
        _require_live_exile_card(card, label=f"index {idx}")
        if card.object_id in seen_ids:
            raise ExilePileError("Exile pile batch cannot repeat the same card")
        seen_ids.add(card.object_id)
        pos = idx if assign_positions else None
        membership = ExilePileMembership(
            pile=pile,
            exile_identity=_current_exile_identity(card),
            zone_timestamp=card.zone_timestamp,
            pile_position=pos,
        )
        retained = list(card_exile_pile_memberships(card))
        duplicate = False
        for existing in retained:
            if existing.pile == pile:
                if existing.pile_position != pos:
                    raise ExilePileError("Card is already tagged in this pile with a different position")
                membership = existing
                duplicate = True
                break
        if not duplicate:
            retained.append(membership)
        staged.append((card, [m.to_dict() for m in retained], membership))

    for card, payload, _ in staged:
        card.annotations[EXILE_PILE_TAG_ANNOTATION] = payload
    return tuple(m for _, _, m in staged)


def untag_card_from_exile_pile(card: Any, *, pile: ExilePileKey) -> bool:
    """Remove one pile membership tag from a card without altering other provenance tags."""
    if not isinstance(pile, ExilePileKey):
        raise ExilePileError("pile must be an ExilePileKey")
    raw = card.annotations.get(EXILE_PILE_TAG_ANNOTATION)
    if raw is None:
        return False
    stored = _stored_memberships(card)
    kept = [m for m in stored if not (m.pile == pile and m.matches_card(card))]
    removed = len(kept) != len(stored)
    if removed:
        if kept:
            card.annotations[EXILE_PILE_TAG_ANNOTATION] = [m.to_dict() for m in kept]
        else:
            card.annotations.pop(EXILE_PILE_TAG_ANNOTATION, None)
    return removed


def clear_stale_exile_pile_tags(card: Any) -> int:
    """Prune any exile pile tags invalidated by leaving exile or CR 406.7 re-exile."""
    if EXILE_PILE_TAG_ANNOTATION not in card.annotations:
        return 0
    stored = _stored_memberships(card)
    live = [m for m in stored if m.matches_card(card)]
    removed = len(stored) - len(live)
    if removed:
        if live:
            card.annotations[EXILE_PILE_TAG_ANNOTATION] = [m.to_dict() for m in live]
        else:
            card.annotations.pop(EXILE_PILE_TAG_ANNOTATION, None)
    return removed


def _sort_pile_entries(
    entries: list[tuple[ExilePileMembership, Any]],
) -> list[tuple[ExilePileMembership, Any]]:
    if entries and all(m.pile_position is not None for m, _ in entries):
        return sorted(entries, key=lambda pair: (pair[0].pile_position, pair[0].exile_identity.object_id))
    return sorted(entries, key=lambda pair: pair[0].exile_identity.object_id)


def partition_exile_piles(
    state: Any,
    *,
    owner: str | None = None,
    source_object_id: str | None = None,
    provenance_kind: ExileProvenanceKind | None = None,
    pile_id: str | None = None,
) -> dict[ExilePileKey, ExilePilePartition]:
    """Partition live exiled pile members into face-down and face-up tuples per pile."""
    if provenance_kind is not None and not isinstance(provenance_kind, ExileProvenanceKind):
        raise ExilePileError("provenance_kind must be an ExileProvenanceKind")
    grouped: dict[ExilePileKey, list[tuple[ExilePileMembership, Any]]] = {}
    for object_id, card in state.cards.items():
        if object_id != card.object_id or card.zone != "exile":
            continue
        if owner is not None and card.owner != owner:
            continue
        for membership in card_exile_pile_memberships(card):
            pile = membership.pile
            if source_object_id is not None and pile.source_object_id != source_object_id:
                continue
            if provenance_kind is not None and pile.provenance_kind is not provenance_kind:
                continue
            if pile_id is not None and pile.pile_id != pile_id:
                continue
            grouped.setdefault(pile, []).append((membership, card))

    partitions: dict[ExilePileKey, ExilePilePartition] = {}
    for pile, entries in grouped.items():
        ordered = _sort_pile_entries(entries)
        face_down = tuple(m.exile_identity for m, card in ordered if getattr(card, "face_down", False))
        face_up = tuple(m.exile_identity for m, card in ordered if not getattr(card, "face_down", False))
        partitions[pile] = ExilePilePartition(pile=pile, face_down=face_down, face_up=face_up)
    return partitions


def partition_cards_by_exile_face_status(state: Any, *, pile: ExilePileKey) -> ExilePilePartition:
    """Return the face-down / face-up partition for a single pile."""
    if not isinstance(pile, ExilePileKey):
        raise ExilePileError("pile must be an ExilePileKey")
    partitions = partition_exile_piles(
        state,
        source_object_id=pile.source_object_id,
        provenance_kind=pile.provenance_kind,
        pile_id=pile.pile_id,
    )
    return partitions.get(pile, ExilePilePartition(pile=pile, face_down=(), face_up=()))


def partition_cross_source_provenance(card: Any) -> dict[ExileProvenanceKind, tuple[ExilePileKey, ...]]:
    """Group all live exile provenance keys on one card by provenance kind (CR 406.5)."""
    grouped: dict[ExileProvenanceKind, list[ExilePileKey]] = {}
    for membership in card_exile_pile_memberships(card):
        grouped.setdefault(membership.pile.provenance_kind, []).append(membership.pile)
    return {kind: tuple(keys) for kind, keys in grouped.items()}


def project_exile_pile_for_viewer(
    state: Any,
    *,
    pile: ExilePileKey,
    viewer: str,
) -> ExilePileView:
    """Project one pile for ``viewer`` without leaking unauthorized face-down identities."""
    if not isinstance(pile, ExilePileKey):
        raise ExilePileError("pile must be an ExilePileKey")
    _require_non_empty_str(viewer, "viewer", exact_strip=True)
    partition = partition_cards_by_exile_face_status(state, pile=pile)
    viewer_active = _is_active_seat(state, viewer)
    visible_fd: list[ExiledObjectIdentity] = []
    hidden_count = 0
    for identity in partition.face_down:
        card = state.cards.get(identity.object_id)
        if viewer_active and card is not None and viewer in _face_down_viewers(state, card):
            visible_fd.append(identity)
        else:
            hidden_count += 1
    return ExilePileView(
        pile=pile,
        face_down_count=len(partition.face_down),
        face_up_members=partition.face_up,
        visible_face_down_members=tuple(visible_fd),
        hidden_face_down_count=hidden_count,
    )


def build_pile_choice_request(
    state: Any,
    *,
    pile: ExilePileKey,
    chooser: str,
    selection_mode: str = "pile",
    count: int = 1,
    require_face_down: bool = True,
    prompt: str | None = None,
) -> ExilePileChoiceRequest:
    """Validate and construct a privacy-safe pile-level choice request (CR 406.4)."""
    if not _is_active_seat(state, chooser):
        raise ExilePileError("Pile chooser must be an active player in the game")
    if selection_mode not in VALID_PILE_SELECTION_MODES:
        raise ExilePileError(f"Unsupported pile selection mode: {selection_mode!r}")
    if type(count) is not int or count < 1:
        raise ExilePileError("Choice count must be a positive integer")
    partition = partition_cards_by_exile_face_status(state, pile=pile)
    eligible_count = len(partition.face_down) if require_face_down else partition.total_count
    if eligible_count < count:
        raise ExilePileError(
            f"Pile {pile.pile_id!r} has only {eligible_count} eligible card(s); cannot select {count}"
        )
    text = prompt or (
        f"Choose {count} card(s) at random from exile pile {pile.pile_id}."
        if selection_mode == "random_from_pile"
        else f"Choose exile pile {pile.pile_id}."
    )
    return ExilePileChoiceRequest(
        pile=pile,
        chooser=chooser,
        selection_mode=selection_mode,
        count=count,
        face_down_count=len(partition.face_down),
        face_up_count=len(partition.face_up),
        prompt=text,
    )


def validate_pile_choice(
    state: Any,
    *,
    available_piles: Sequence[ExilePileKey],
    chosen_pile: ExilePileKey,
    chooser: str,
    require_non_empty: bool = True,
    require_face_down: bool = False,
) -> ExilePilePartition:
    """Validate a player's choice of one exile pile against live state."""
    if not _is_active_seat(state, chooser):
        raise ExilePileError("Pile chooser must be an active player in the game")
    if not isinstance(chosen_pile, ExilePileKey):
        raise ExilePileError("chosen_pile must be an ExilePileKey")
    allowed = tuple(available_piles)
    if any(not isinstance(p, ExilePileKey) for p in allowed):
        raise ExilePileError("available_piles must contain ExilePileKey instances")
    if chosen_pile not in allowed:
        raise ExilePileError("Chosen pile is not in the legal available piles")
    partition = partition_cards_by_exile_face_status(state, pile=chosen_pile)
    if require_non_empty and partition.is_empty:
        raise ExilePileError("Chosen exile pile is empty")
    if require_face_down and not partition.face_down:
        raise ExilePileError("Chosen exile pile has no face-down cards")
    return partition


def select_random_from_exile_pile(
    state: Any,
    *,
    pile: ExilePileKey,
    actor: str,
    count: int = 1,
    face_down_only: bool = True,
    rng_state: ExilePileRngState | None = None,
    seed: Any = None,
    instruction_key: str,
    exclude_object_ids: frozenset[str] = frozenset(),
) -> tuple[ExilePileRandomReceipt, ExilePileRngState]:
    """Deterministically and replayably sample ``count`` distinct cards from one exile pile.

    Callers supply exactly one of ``rng_state`` (explicit continuation state) or
    ``seed`` (initializes a fresh deterministic RNG state). Global RNG state is
    never read or mutated.
    """
    if not _is_active_seat(state, actor):
        raise ExilePileError("Random pile selection actor must be an active player in the game")
    if not isinstance(pile, ExilePileKey):
        raise ExilePileError("pile must be an ExilePileKey")
    if type(count) is not int or count < 1:
        raise ExilePileError("Random selection count must be a positive integer")
    _require_non_empty_str(instruction_key, "instruction_key")
    if (rng_state is None) == (seed is None):
        raise ExilePileError("Provide exactly one of rng_state or seed")
    if rng_state is not None and not isinstance(rng_state, ExilePileRngState):
        raise ExilePileError("rng_state must be an ExilePileRngState")

    partition = partition_cards_by_exile_face_status(state, pile=pile)
    pool = partition.face_down if face_down_only else partition.all_members
    eligible = sorted(
        (identity for identity in pool if identity.object_id not in exclude_object_ids),
        key=lambda identity: identity.object_id,
    )
    if len(eligible) < count:
        raise ExilePileError(
            f"Pile {pile.pile_id!r} has only {len(eligible)} eligible card(s); cannot sample {count}"
        )

    pre_state = (
        rng_state
        if rng_state is not None
        else ExilePileRngState.from_seed(seed, instruction_key=instruction_key, seat=actor)
    )
    rng = pre_state.to_random()
    selected = tuple(rng.sample(eligible, count))
    post_state = ExilePileRngState.from_random(rng)
    receipt = ExilePileRandomReceipt(
        schema_version=EXILE_PILE_SCHEMA_VERSION,
        pile=pile,
        instruction_key=instruction_key,
        actor=actor,
        count=count,
        selected=selected,
        pre_rng_state_digest=pre_state.digest(),
        post_rng_state_digest=post_state.digest(),
        pool_size=len(eligible),
    )
    return receipt, post_state


def verify_random_pile_receipt(
    state: Any,
    receipt: ExilePileRandomReceipt,
    *,
    pre_rng_state: ExilePileRngState | None = None,
    seed: Any = None,
    expected_instruction_key: str | None = None,
    face_down_only: bool = True,
    exclude_object_ids: frozenset[str] = frozenset(),
) -> bool:
    """Verify a stored random selection receipt against an explicit pre-selection RNG state or seed."""
    if not isinstance(receipt, ExilePileRandomReceipt):
        return False
    if (pre_rng_state is None) == (seed is None):
        return False
    if expected_instruction_key is not None and receipt.instruction_key != expected_instruction_key:
        return False
    if seed is not None:
        try:
            resolved_pre = ExilePileRngState.from_seed(
                seed, instruction_key=receipt.instruction_key, seat=receipt.actor
            )
        except ExilePileError:
            return False
    else:
        if not isinstance(pre_rng_state, ExilePileRngState):
            return False
        resolved_pre = pre_rng_state
    if resolved_pre.digest() != receipt.pre_rng_state_digest:
        return False
    try:
        replayed, post_state = select_random_from_exile_pile(
            state,
            pile=receipt.pile,
            actor=receipt.actor,
            count=receipt.count,
            face_down_only=face_down_only,
            rng_state=resolved_pre,
            instruction_key=receipt.instruction_key,
            exclude_object_ids=exclude_object_ids,
        )
    except ExilePileError:
        return False
    return replayed == receipt and post_state.digest() == receipt.post_rng_state_digest


def pending_post_payment_reveal(card: Any) -> PendingPostPaymentReveal | None:
    """Return the live pending post-payment reveal marker on ``card``, if any."""
    if card is None or PENDING_POST_PAYMENT_REVEAL_ANNOTATION not in card.annotations:
        return None
    raw = card.annotations[PENDING_POST_PAYMENT_REVEAL_ANNOTATION]
    marker = PendingPostPaymentReveal.from_dict(raw)
    if marker.exile_identity.object_id != card.object_id or marker.exile_identity.ref != card.ref:
        raise ExilePileError("Pending reveal marker belongs to a different physical card")
    return marker if marker.matches_card(card) else None


def mark_pending_post_payment_reveal(
    card: Any,
    *,
    payment_token: str,
    action_id: str,
    viewers: Sequence[str],
    pile: ExilePileKey | None = None,
) -> PendingPostPaymentReveal:
    """Defer revealing a face-down exiled card until full cost payment completes (CR 406.4)."""
    _require_live_exile_card(card)
    if not getattr(card, "face_down", False):
        raise ExilePileError("Post-payment reveal marker requires a currently face-down exiled card")
    existing = pending_post_payment_reveal(card)
    if existing is not None:
        raise ExilePileError("Card already has an active pending post-payment reveal marker")
    if pile is not None:
        if not any(m.pile == pile for m in card_exile_pile_memberships(card)):
            raise ExilePileError("Card does not currently belong to the specified exile pile")
    marker = PendingPostPaymentReveal(
        exile_identity=_current_exile_identity(card),
        zone_timestamp=card.zone_timestamp,
        payment_token=payment_token,
        action_id=action_id,
        viewers=_require_unique_seats(viewers, "viewers"),
        pile=pile,
    )
    card.annotations[PENDING_POST_PAYMENT_REVEAL_ANNOTATION] = marker.to_dict()
    return marker


def commit_post_payment_reveal(
    card: Any,
    *,
    payment_token: str,
    payment_completed: bool,
) -> bool:
    """Reveal a face-down exiled card ONLY after cost payment is strictly complete (CR 406.4)."""
    if payment_completed is not True:
        raise ExilePileError("Cannot reveal before cost payment is complete")
    _require_live_exile_card(card)
    marker = pending_post_payment_reveal(card)
    if marker is None:
        raise ExilePileError("Card has no active pending post-payment reveal marker")
    if marker.payment_token != payment_token:
        raise ExilePileError("Payment token does not match the pending reveal marker")
    revealed = _reveal_exiled_card(card, viewers=marker.viewers)
    card.annotations.pop(PENDING_POST_PAYMENT_REVEAL_ANNOTATION, None)
    return revealed


def cancel_post_payment_reveal(card: Any, *, payment_token: str) -> bool:
    """Roll back a pending post-payment reveal marker without revealing the card."""
    marker = pending_post_payment_reveal(card)
    if marker is None:
        return False
    if marker.payment_token != payment_token:
        raise ExilePileError("Payment token does not match the pending reveal marker")
    card.annotations.pop(PENDING_POST_PAYMENT_REVEAL_ANNOTATION, None)
    return True


def validate_quality_constrained_face_down_cast(
    state: Any,
    card: Any,
    *,
    viewer: str,
    required_types_any: Sequence[str] = (),
    min_mana_value: int | None = None,
    max_mana_value: int | None = None,
    card_characteristics_getter: Callable[[Any], Mapping[str, Any]] | None = None,
) -> QualityConstrainedCastResult:
    """Validate a CR 406.3b quality-constrained cast from face-down exile without probing leaks.

    Unauthorized viewers never trigger ``card_characteristics_getter`` and receive
    ``matched_qualities=None`` so hidden front-face characteristics cannot be inferred.
    """
    _require_live_exile_card(card)
    _require_non_empty_str(viewer, "viewer", exact_strip=True)
    if not getattr(card, "face_down", False):
        raise ExilePileError("Quality-constrained face-down cast check requires a face-down exiled card")
    types_any = tuple(_require_non_empty_str(t, "required_types_any entry", exact_strip=True).lower() for t in required_types_any)
    if min_mana_value is not None and (type(min_mana_value) is not int or min_mana_value < 0):
        raise ExilePileError("min_mana_value must be None or a non-negative integer")
    if max_mana_value is not None and (type(max_mana_value) is not int or max_mana_value < 0):
        raise ExilePileError("max_mana_value must be None or a non-negative integer")
    if min_mana_value is not None and max_mana_value is not None and min_mana_value > max_mana_value:
        raise ExilePileError("min_mana_value cannot exceed max_mana_value")

    required: dict[str, Any] = {
        "types_any": list(types_any),
        "min_mana_value": min_mana_value,
        "max_mana_value": max_mana_value,
    }
    identity = _current_exile_identity(card)
    if not _is_active_seat(state, viewer) or viewer not in _face_down_viewers(state, card):
        return QualityConstrainedCastResult(
            allowed=False,
            exile_identity=identity,
            viewer=viewer,
            required_qualities=required,
            matched_qualities=None,
            reason="unauthorized_face_down_viewer",
        )
    if card_characteristics_getter is None:
        raise ExilePileError("card_characteristics_getter is required for authorized quality checks")

    chars = card_characteristics_getter(card)
    if not isinstance(chars, Mapping):
        raise ExilePileError("card_characteristics_getter must return a mapping")
    card_types = {str(t).lower() for t in chars.get("types", ())}
    mana_value = chars.get("mana_value")
    if (min_mana_value is not None or max_mana_value is not None) and type(mana_value) is not int:
        return QualityConstrainedCastResult(
            allowed=False,
            exile_identity=identity,
            viewer=viewer,
            required_qualities=required,
            matched_qualities={"types": sorted(card_types), "mana_value": mana_value},
            reason="missing_mana_value",
        )
    matched = {"types": sorted(card_types), "mana_value": mana_value}
    if types_any and not card_types.intersection(types_any):
        return QualityConstrainedCastResult(
            allowed=False,
            exile_identity=identity,
            viewer=viewer,
            required_qualities=required,
            matched_qualities=matched,
            reason="type_mismatch",
        )
    if min_mana_value is not None and mana_value < min_mana_value:
        return QualityConstrainedCastResult(
            allowed=False,
            exile_identity=identity,
            viewer=viewer,
            required_qualities=required,
            matched_qualities=matched,
            reason="mana_value_below_minimum",
        )
    if max_mana_value is not None and mana_value > max_mana_value:
        return QualityConstrainedCastResult(
            allowed=False,
            exile_identity=identity,
            viewer=viewer,
            required_qualities=required,
            matched_qualities=matched,
            reason="mana_value_above_maximum",
        )
    return QualityConstrainedCastResult(
        allowed=True,
        exile_identity=identity,
        viewer=viewer,
        required_qualities=required,
        matched_qualities=matched,
        reason="ok",
    )


__all__ = [
    "EXILE_PILE_RANDOM_NAMESPACE",
    "EXILE_PILE_RNG_SCHEMA_VERSION",
    "EXILE_PILE_SCHEMA_VERSION",
    "EXILE_PILE_TAG_ANNOTATION",
    "ExilePileChoiceRequest",
    "ExilePileError",
    "ExilePileKey",
    "ExilePileMembership",
    "ExilePilePartition",
    "ExilePileRandomReceipt",
    "ExilePileRngState",
    "ExilePileView",
    "ExileProvenanceKind",
    "PENDING_POST_PAYMENT_REVEAL_ANNOTATION",
    "PendingPostPaymentReveal",
    "QualityConstrainedCastResult",
    "VALID_PILE_SELECTION_MODES",
    "build_pile_choice_request",
    "cancel_post_payment_reveal",
    "card_exile_pile_memberships",
    "clear_stale_exile_pile_tags",
    "commit_post_payment_reveal",
    "mark_pending_post_payment_reveal",
    "partition_cards_by_exile_face_status",
    "partition_cross_source_provenance",
    "partition_exile_piles",
    "pending_post_payment_reveal",
    "project_exile_pile_for_viewer",
    "select_random_from_exile_pile",
    "tag_card_for_exile_pile",
    "tag_exile_pile_batch",
    "untag_card_from_exile_pile",
    "validate_pile_choice",
    "validate_quality_constrained_face_down_cast",
    "verify_random_pile_receipt",
]
