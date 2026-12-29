"""Neutral runtime and capability owner for corrupted per-opponent graveyard reanimation.

CR 110.2, 115.1a, 400.3, 400.7, 601.2c, 608.2b, 608.2c, 608.2h:
"Return up to one target creature card from your graveyard to the battlefield.
Corrupted — For each opponent who has three or more poison counters as you cast
this spell, put up to one target creature card from that player's graveyard onto
the battlefield under your control."

The qualifying opponent set is snapshotted once as the spell is cast (CR 601.2c)
and stored in ``CorruptedCastSnapshot``. Resolution (CR 608.2b) revalidates each
announced target against its graveyard incarnation, owner seat, and card types,
never re-checking poison counters. Surviving targets enter the battlefield
simultaneously under the spell controller's control via
``ZoneTransitionOwner.move_cards_simultaneously``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from ..team import TeamLedger
from ..util import stable_json


FIELD = "corrupted_opponent_check_version"
VERSION = 1
SPEC_FIELD = "corrupted_opponent_reanimate"
SCHEMA_FIELD = "corrupted_opponent_graveyard_groups"
SNAPSHOT_FIELD = "corrupted_opponents_at_cast"
OPERATION = "corrupted_opponent_reanimate"
CAPABILITY = "target.graveyard.corrupted_opponent_reanimate"
MECHANIC = "corrupted-opponent-graveyard-reanimate"
TEMPLATE = "corrupted-opponent-graveyard-reanimate-v1"
SELF_GROUP_ID = "self_graveyard"
DEFAULT_POISON_THRESHOLD = 3

SUPPORTED_CARD_TYPES = frozenset({
    "artifact",
    "battle",
    "creature",
    "enchantment",
    "land",
    "planeswalker",
})

DEPENDENCIES = (
    CAPABILITY,
    "target.set.one_per_player",
    "target.revalidate_resolution",
    "zone.reanimate.fixed_target",
    "zone.change.destination_replacement",
)

_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD, "targets"})
_ALLOWED_SPEC_KEYS = frozenset({
    "controller",
    "card_types",
    "poison_threshold",
    "include_self_graveyard",
    "tapped",
})
_ALLOWED_TEMPLATE_SCHEMA_KEYS = frozenset({
    SCHEMA_FIELD,
    "globally_distinct",
    "card_types",
    "poison_threshold",
    "include_self_graveyard",
    "groups",
})
_ALLOWED_SNAPSHOT_KEYS = frozenset({
    "controller",
    "poison_threshold",
    "opponents_poison",
    "qualified_opponents",
})
_ALLOWED_GROUP_KEYS = frozenset({
    "id",
    "zones",
    "categories",
    "types_any",
    "token",
    "owner_relation",
    "owner_seat",
    "min",
    "max",
})
_ALLOWED_TEMPLATE_GROUP_KEYS = frozenset({
    "id",
    "zones",
    "categories",
    "types_any",
    "token",
    "owner_relation",
    "min",
    "max",
})


def _canonical_card_types(card_types: Any) -> tuple[str, ...]:
    if isinstance(card_types, (str, bytes)) or not isinstance(card_types, Iterable):
        raise ValueError("card_types must be a nonempty iterable of permanent card types")
    seen: set[str] = set()
    ordered: list[str] = []
    for raw in card_types:
        if type(raw) is not str:
            raise ValueError("Card type entries must be strings")
        value = raw.strip().casefold()
        if value != raw or value not in SUPPORTED_CARD_TYPES:
            raise ValueError(f"Unsupported permanent card type: {raw!r}")
        if value in seen:
            raise ValueError(f"Duplicate permanent card type: {raw!r}")
        seen.add(value)
        ordered.append(value)
    if not ordered:
        raise ValueError("card_types must contain at least one permanent card type")
    canonical = tuple(sorted(ordered))
    if tuple(ordered) != canonical:
        raise ValueError("card_types must be canonically sorted")
    return canonical


def _validate_positive_int(value: Any, *, label: str) -> int:
    if type(value) is not int or value < 1:
        raise ValueError(f"{label} must be a positive integer")
    return value


def _opponent_group_id(seat: str) -> str:
    return f"seat_{seat.casefold()}"


@dataclass(frozen=True, slots=True)
class CorruptedOpponentReanimateSpec:
    """Closed specification for cast-time corrupted opponent graveyard reanimation."""

    controller: str = "$controller"
    card_types: tuple[str, ...] = ("creature",)
    poison_threshold: int = DEFAULT_POISON_THRESHOLD
    include_self_graveyard: bool = True
    tapped: bool = False

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("controller must be a nonempty string")
        object.__setattr__(self, "card_types", _canonical_card_types(self.card_types))
        _validate_positive_int(self.poison_threshold, label="poison_threshold")
        if type(self.include_self_graveyard) is not bool:
            raise ValueError("include_self_graveyard must be a boolean")
        if type(self.tapped) is not bool:
            raise ValueError("tapped must be a boolean")

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "card_types": list(self.card_types),
            "poison_threshold": self.poison_threshold,
            "include_self_graveyard": self.include_self_graveyard,
            "tapped": self.tapped,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> CorruptedOpponentReanimateSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("Corrupted opponent reanimate spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("Corrupted opponent reanimate spec has invalid keys")
        raw_types = data["card_types"]
        return cls(
            controller=data["controller"],
            card_types=tuple(raw_types) if isinstance(raw_types, (list, tuple)) else raw_types,
            poison_threshold=data["poison_threshold"],
            include_self_graveyard=data["include_self_graveyard"],
            tapped=data["tapped"],
        )


@dataclass(frozen=True, slots=True)
class CorruptedCastSnapshot:
    """Frozen poison-counter snapshot captured as a corrupted spell is cast (CR 601.2c)."""

    controller: str
    poison_threshold: int
    opponents_poison: tuple[tuple[str, int], ...]
    qualified_opponents: tuple[str, ...]

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("Snapshot controller must be a nonempty string")
        _validate_positive_int(self.poison_threshold, label="poison_threshold")
        if not isinstance(self.opponents_poison, tuple):
            raise ValueError("opponents_poison must be a tuple of (seat, count) pairs")
        seen: set[str] = set()
        expected_qualified: list[str] = []
        for entry in self.opponents_poison:
            if not isinstance(entry, tuple) or len(entry) != 2:
                raise ValueError("opponents_poison entries must be (seat, poison) pairs")
            seat, count = entry
            if type(seat) is not str or not seat.strip() or seat == self.controller:
                raise ValueError(f"Invalid opponent seat in cast snapshot: {seat!r}")
            if seat in seen:
                raise ValueError(f"Duplicate opponent seat in cast snapshot: {seat!r}")
            if type(count) is not int or count < 0:
                raise ValueError(f"Invalid poison counter count for {seat!r}: {count!r}")
            seen.add(seat)
            if count >= self.poison_threshold:
                expected_qualified.append(seat)
        if not isinstance(self.qualified_opponents, tuple) or self.qualified_opponents != tuple(expected_qualified):
            raise ValueError("qualified_opponents must match opponents meeting poison_threshold in order")

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "poison_threshold": self.poison_threshold,
            "opponents_poison": [[seat, count] for seat, count in self.opponents_poison],
            "qualified_opponents": list(self.qualified_opponents),
        }

    @classmethod
    def from_dict(cls, raw: Any) -> CorruptedCastSnapshot:
        if not isinstance(raw, Mapping):
            raise ValueError("Cast snapshot must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SNAPSHOT_KEYS:
            raise ValueError("Cast snapshot has invalid keys")
        raw_pairs = data["opponents_poison"]
        raw_qualified = data["qualified_opponents"]
        if not isinstance(raw_pairs, (list, tuple)) or not isinstance(raw_qualified, (list, tuple)):
            raise ValueError("Cast snapshot opponent collections must be sequences")
        pairs: list[tuple[str, int]] = []
        for item in raw_pairs:
            if not isinstance(item, (list, tuple)) or len(item) != 2:
                raise ValueError("Cast snapshot opponents_poison entries must be 2-element pairs")
            pairs.append((item[0], item[1]))
        return cls(
            controller=data["controller"],
            poison_threshold=data["poison_threshold"],
            opponents_poison=tuple(pairs),
            qualified_opponents=tuple(raw_qualified),
        )


@dataclass(frozen=True, slots=True)
class CorruptedOpponentReanimateResult:
    """Committed outcome of resolving one corrupted per-opponent graveyard reanimation."""

    controller: str
    qualified_opponents: tuple[str, ...]
    announced_targets: tuple[tuple[str, str], ...]
    reanimated_refs: tuple[str, ...]
    reanimated_object_ids: tuple[str, ...]
    redirected_refs: tuple[str, ...]
    fizzled_targets: tuple[tuple[str, str], ...]
    all_targets_illegal: bool
    no_targets_chosen: bool
    cast_snapshot: CorruptedCastSnapshot


def corrupted_opponent_reanimate_effect(
    *,
    controller: str = "$controller",
    card_types: Sequence[str] = ("creature",),
    poison_threshold: int = DEFAULT_POISON_THRESHOLD,
    include_self_graveyard: bool = True,
    tapped: bool = False,
) -> dict[str, Any]:
    """Build the closed effect dict for corrupted per-opponent graveyard reanimation."""
    spec = CorruptedOpponentReanimateSpec(
        controller=controller,
        card_types=tuple(card_types),
        poison_threshold=poison_threshold,
        include_self_graveyard=include_self_graveyard,
        tapped=tapped,
    )
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
        "targets": "$targets",
    }


def _template_groups(
    *,
    card_types: tuple[str, ...],
    include_self_graveyard: bool,
) -> list[dict[str, Any]]:
    groups: list[dict[str, Any]] = []
    if include_self_graveyard:
        groups.append({
            "id": SELF_GROUP_ID,
            "zones": ["graveyard"],
            "categories": ["card"],
            "types_any": list(card_types),
            "token": False,
            "owner_relation": "you",
            "min": 0,
            "max": 1,
        })
    groups.append({
        "id": "corrupted_opponent_graveyard",
        "zones": ["graveyard"],
        "categories": ["card"],
        "types_any": list(card_types),
        "token": False,
        "owner_relation": "opponent",
        "min": 0,
        "max": 1,
    })
    return groups


def corrupted_opponent_target_schema(
    *,
    card_types: Sequence[str] = ("creature",),
    poison_threshold: int = DEFAULT_POISON_THRESHOLD,
    include_self_graveyard: bool = True,
) -> dict[str, Any]:
    """Return the unbound template target schema before cast-time opponent binding."""
    canonical_types = _canonical_card_types(tuple(card_types))
    _validate_positive_int(poison_threshold, label="poison_threshold")
    if type(include_self_graveyard) is not bool:
        raise ValueError("include_self_graveyard must be a boolean")
    return {
        SCHEMA_FIELD: True,
        "globally_distinct": True,
        "card_types": list(canonical_types),
        "poison_threshold": poison_threshold,
        "include_self_graveyard": include_self_graveyard,
        "groups": _template_groups(
            card_types=canonical_types,
            include_self_graveyard=include_self_graveyard,
        ),
    }


def parse_corrupted_opponent_reanimate_effect(
    effect: Any,
    *,
    expected_controller: str | None = None,
) -> CorruptedOpponentReanimateSpec:
    """Validate and decode one closed corrupted opponent reanimate effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("Corrupted opponent reanimate effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != OPERATION
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
        or raw.get("targets") != "$targets"
    ):
        raise ValueError("Corrupted opponent reanimate effect has an invalid shape or version")
    spec = CorruptedOpponentReanimateSpec.from_dict(raw[SPEC_FIELD])
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError("Corrupted opponent reanimate effect controller mismatch")
    return spec


def parse_corrupted_opponent_schema(schema: Any) -> tuple[tuple[str, ...], int, bool]:
    """Validate an unbound corrupted opponent template target schema."""
    if not isinstance(schema, Mapping):
        raise ValueError("Corrupted opponent target schema must be a mapping")
    raw = thaw_value(schema)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_TEMPLATE_SCHEMA_KEYS
        or raw.get(SCHEMA_FIELD) is not True
        or raw.get("globally_distinct") is not True
    ):
        raise ValueError("Corrupted opponent target schema has invalid structure")
    raw_types = raw["card_types"]
    if not isinstance(raw_types, list):
        raise ValueError("Corrupted opponent target schema card_types must be a list")
    canonical_types = _canonical_card_types(tuple(raw_types))
    threshold = _validate_positive_int(raw["poison_threshold"], label="poison_threshold")
    include_self = raw["include_self_graveyard"]
    if type(include_self) is not bool:
        raise ValueError("include_self_graveyard must be a boolean")
    expected_groups = _template_groups(
        card_types=canonical_types,
        include_self_graveyard=include_self,
    )
    raw_groups = raw["groups"]
    if not isinstance(raw_groups, list) or len(raw_groups) != len(expected_groups):
        raise ValueError("Corrupted opponent target schema groups do not match template")
    for actual, expected in zip(raw_groups, expected_groups, strict=True):
        if (
            not isinstance(actual, Mapping)
            or set(actual) != _ALLOWED_TEMPLATE_GROUP_KEYS
            or type(actual.get("token")) is not bool
            or type(actual.get("min")) is not int
            or type(actual.get("max")) is not int
            or actual != expected
        ):
            raise ValueError("Corrupted opponent target schema group mismatch")
    return canonical_types, threshold, include_self


def is_corrupted_opponent_schema(schema: Any) -> bool:
    """Return True iff ``schema`` is a valid unbound corrupted opponent target schema."""
    try:
        parse_corrupted_opponent_schema(schema)
    except (TypeError, ValueError, KeyError):
        return False
    return True


def player_poison_counters(host: Any, seat: str) -> int:
    """Read a live player's authoritative poison counter total; fail closed if missing."""
    players = getattr(getattr(host, "state", None), "players", None)
    if not isinstance(players, Mapping) or seat not in players:
        raise GameRuleError(f"Unknown player seat for poison check: {seat!r}")
    poison = getattr(players[seat], "poison", None)
    if type(poison) is not int or poison < 0:
        raise GameRuleError(f"Invalid poison counter state for seat {seat!r}")
    return poison


def active_opponents_for(host: Any, controller: str) -> tuple[str, ...]:
    """Return active opponent seats in seat order using the authoritative TeamLedger."""
    seats = tuple(host.active_seats)
    if type(controller) is not str or controller not in seats:
        raise GameRuleError("Corrupted opponent check requires an active controller seat")
    teams = TeamLedger.read(host.state)
    return tuple(seat for seat in seats if teams.are_opponents(controller, seat))


def capture_corrupted_opponents_at_cast(
    host: Any,
    controller: str,
    *,
    poison_threshold: int = DEFAULT_POISON_THRESHOLD,
) -> CorruptedCastSnapshot:
    """Snapshot every live opponent's poison counters as the spell is cast (CR 601.2c)."""
    try:
        threshold = _validate_positive_int(poison_threshold, label="poison_threshold")
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    opponents = active_opponents_for(host, controller)
    pairs = tuple((seat, player_poison_counters(host, seat)) for seat in opponents)
    qualified = tuple(seat for seat, count in pairs if count >= threshold)
    return CorruptedCastSnapshot(
        controller=controller,
        poison_threshold=threshold,
        opponents_poison=pairs,
        qualified_opponents=qualified,
    )


def _concrete_groups_for_snapshot(
    *,
    card_types: tuple[str, ...],
    include_self_graveyard: bool,
    snapshot: CorruptedCastSnapshot,
) -> list[dict[str, Any]]:
    groups: list[dict[str, Any]] = []
    if include_self_graveyard:
        groups.append({
            "id": SELF_GROUP_ID,
            "zones": ["graveyard"],
            "categories": ["card"],
            "types_any": list(card_types),
            "token": False,
            "owner_relation": "you",
            "owner_seat": snapshot.controller,
            "min": 0,
            "max": 1,
        })
    for seat in snapshot.qualified_opponents:
        groups.append({
            "id": _opponent_group_id(seat),
            "zones": ["graveyard"],
            "categories": ["card"],
            "types_any": list(card_types),
            "token": False,
            "owner_relation": "opponent",
            "owner_seat": seat,
            "min": 0,
            "max": 1,
        })
    return groups


def bind_corrupted_opponent_target_schema(
    host: Any,
    controller: str,
    schema: Any,
) -> tuple[dict[str, Any], CorruptedCastSnapshot]:
    """Bind the unbound template target schema using the cast-time poison snapshot."""
    try:
        card_types, threshold, include_self = parse_corrupted_opponent_schema(schema)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    snapshot = capture_corrupted_opponents_at_cast(
        host,
        controller,
        poison_threshold=threshold,
    )
    bound = {
        "globally_distinct": True,
        "groups": _concrete_groups_for_snapshot(
            card_types=card_types,
            include_self_graveyard=include_self,
            snapshot=snapshot,
        ),
        SNAPSHOT_FIELD: snapshot.to_dict(),
    }
    return bound, snapshot


def _allowed_group_owners(
    *,
    include_self_graveyard: bool,
    snapshot: CorruptedCastSnapshot,
) -> dict[str, str]:
    mapping: dict[str, str] = {}
    if include_self_graveyard:
        mapping[SELF_GROUP_ID] = snapshot.controller
    for seat in snapshot.qualified_opponents:
        mapping[_opponent_group_id(seat)] = seat
    return mapping


def _card_effective_types(host: Any, card: Any) -> set[str]:
    data = host._effective_card_data(card)
    if not isinstance(data, Mapping):
        raise ValueError("Effective card characteristics must be a mapping")
    type_line = str(data.get("type_line") or "")
    card_types = host._type_parts(type_line)[0]
    return {str(t).casefold() for t in card_types}


def _find_graveyard_card_by_ref(host: Any, ref: str) -> Any | None:
    return next(
        (
            entry
            for entry in host.state.cards.values()
            if entry.ref == ref
            and getattr(entry, "is_card_object", False)
            and entry.zone == "graveyard"
        ),
        None,
    )


def validate_corrupted_opponent_target_selection(
    host: Any,
    *,
    controller: str,
    schema: Any,
    cast_snapshot: CorruptedCastSnapshot,
    target_groups: Mapping[str, Sequence[str]],
) -> dict[str, tuple[str, ...]]:
    """Validate announced cast-time targets against the frozen poison snapshot (CR 601.2c)."""
    if type(controller) is not str or controller not in host.active_seats:
        raise GameRuleError("Corrupted target selection requires an active controller")
    if not isinstance(cast_snapshot, CorruptedCastSnapshot) or cast_snapshot.controller != controller:
        raise GameRuleError("Cast snapshot controller does not match spell controller")
    try:
        card_types, threshold, include_self = parse_corrupted_opponent_schema(schema)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    if cast_snapshot.poison_threshold != threshold:
        raise GameRuleError("Cast snapshot poison threshold does not match target schema")
    if not isinstance(target_groups, Mapping):
        raise GameRuleError("target_groups must be a mapping")

    allowed_owners = _allowed_group_owners(
        include_self_graveyard=include_self,
        snapshot=cast_snapshot,
    )
    unknown = set(target_groups) - set(allowed_owners)
    if unknown:
        raise GameRuleError(f"Illegal target group(s) for corrupted spell: {sorted(unknown)}")

    allowed_types = set(card_types)
    seen_refs: set[str] = set()
    normalized: dict[str, tuple[str, ...]] = {}
    for group_id, owner_seat in allowed_owners.items():
        raw_refs = target_groups.get(group_id, ())
        if isinstance(raw_refs, (str, bytes)) or not isinstance(raw_refs, Sequence):
            raise GameRuleError(f"Target group {group_id!r} must be a sequence of refs")
        if len(raw_refs) > 1:
            raise GameRuleError(f"Target group {group_id!r} allows at most one target")
        if not raw_refs:
            normalized[group_id] = ()
            continue
        ref = raw_refs[0]
        if type(ref) is not str or not ref:
            raise GameRuleError(f"Target group {group_id!r} contains an invalid card ref")
        if ref in seen_refs:
            raise GameRuleError("Corrupted graveyard target groups require distinct targets")
        card = _find_graveyard_card_by_ref(host, ref)
        if card is None:
            raise GameRuleError(f"Target {ref!r} is not a physical card in a graveyard")
        if card.owner != owner_seat:
            raise GameRuleError(f"Target {ref!r} is not in {owner_seat!r}'s graveyard")
        try:
            effective_types = _card_effective_types(host, card)
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise GameRuleError("Could not evaluate targeted graveyard card's types") from exc
        if not (effective_types & allowed_types):
            raise GameRuleError(f"Target {ref!r} does not match required card types")
        seen_refs.add(ref)
        normalized[group_id] = (ref,)
    return normalized


def resolve_corrupted_opponent_reanimate(
    host: Any,
    *,
    actor: str,
    spec: CorruptedOpponentReanimateSpec,
    cast_snapshot: CorruptedCastSnapshot,
    target_groups: Mapping[str, Sequence[str]],
    expected_logical_object_ids: Mapping[str, str] | None = None,
    reason: str = OPERATION,
    replacement_selections: Sequence[str | Mapping[str, Any]] = (),
    stack_item: Any | None = None,
) -> CorruptedOpponentReanimateResult:
    """Revalidate announced targets (without re-checking poison) and reanimate together."""
    if type(actor) is not str or actor not in host.active_seats:
        raise GameRuleError("Corrupted opponent reanimate requires an active acting player")
    if stack_item is not None and getattr(stack_item, "controller", None) != actor:
        raise GameRuleError("Acting player does not control the resolving spell")
    if not isinstance(spec, CorruptedOpponentReanimateSpec):
        raise GameRuleError("Invalid corrupted opponent reanimate spec")
    if not isinstance(cast_snapshot, CorruptedCastSnapshot):
        raise GameRuleError("Invalid corrupted cast snapshot")
    if cast_snapshot.controller != actor:
        raise GameRuleError("Cast snapshot controller does not match acting player")
    if cast_snapshot.poison_threshold != spec.poison_threshold:
        raise GameRuleError("Cast snapshot poison threshold does not match spec")
    if not isinstance(target_groups, Mapping):
        raise GameRuleError("target_groups must be a mapping")
    if not isinstance(replacement_selections, (list, tuple)):
        raise GameRuleError("replacement_selections must be a sequence")
    if expected_logical_object_ids is not None and not isinstance(expected_logical_object_ids, Mapping):
        raise GameRuleError("expected_logical_object_ids must be a mapping")

    allowed_owners = _allowed_group_owners(
        include_self_graveyard=spec.include_self_graveyard,
        snapshot=cast_snapshot,
    )
    unknown = set(target_groups) - set(allowed_owners)
    if unknown:
        raise GameRuleError(f"Illegal target group(s) at resolution: {sorted(unknown)}")

    announced: list[tuple[str, str]] = []
    seen_refs: set[str] = set()
    for group_id in allowed_owners:
        raw_refs = target_groups.get(group_id, ())
        if isinstance(raw_refs, (str, bytes)) or not isinstance(raw_refs, Sequence):
            raise GameRuleError(f"Target group {group_id!r} must be a sequence of refs")
        if len(raw_refs) > 1:
            raise GameRuleError(f"Target group {group_id!r} allows at most one target")
        for ref in raw_refs:
            if type(ref) is not str or not ref:
                raise GameRuleError(f"Target group {group_id!r} contains an invalid card ref")
            if ref in seen_refs:
                raise GameRuleError("Duplicate target ref across corrupted graveyard groups")
            seen_refs.add(ref)
            announced.append((group_id, ref))

    if not announced:
        return CorruptedOpponentReanimateResult(
            controller=actor,
            qualified_opponents=cast_snapshot.qualified_opponents,
            announced_targets=(),
            reanimated_refs=(),
            reanimated_object_ids=(),
            redirected_refs=(),
            fizzled_targets=(),
            all_targets_illegal=False,
            no_targets_chosen=True,
            cast_snapshot=cast_snapshot,
        )

    allowed_types = set(spec.card_types)
    live_seats = set(host.active_seats)
    surviving: list[Any] = []
    fizzled: list[tuple[str, str]] = []
    for group_id, ref in announced:
        owner_seat = allowed_owners[group_id]
        if owner_seat not in live_seats:
            fizzled.append((ref, "owner_departed"))
            continue
        card = _find_graveyard_card_by_ref(host, ref)
        if card is None:
            fizzled.append((ref, "left_graveyard"))
            continue
        if expected_logical_object_ids is not None and ref in expected_logical_object_ids:
            if card.logical_object_id != expected_logical_object_ids[ref]:
                fizzled.append((ref, "incarnation_changed"))
                continue
        if card.owner != owner_seat:
            fizzled.append((ref, "illegal_owner"))
            continue
        try:
            effective_types = _card_effective_types(host, card)
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise GameRuleError("Could not evaluate targeted graveyard card's types") from exc
        if not (effective_types & allowed_types):
            fizzled.append((ref, "illegal_type"))
            continue
        surviving.append(card)

    if not surviving:
        return CorruptedOpponentReanimateResult(
            controller=actor,
            qualified_opponents=cast_snapshot.qualified_opponents,
            announced_targets=tuple(announced),
            reanimated_refs=(),
            reanimated_object_ids=(),
            redirected_refs=(),
            fizzled_targets=tuple(fizzled),
            all_targets_illegal=True,
            no_targets_chosen=False,
            cast_snapshot=cast_snapshot,
        )

    from ..zone_transitions import ZoneTransitionOwner

    changes = tuple((card.object_id, "battlefield") for card in surviving)
    controllers = {card.object_id: actor for card in surviving}
    moved = ZoneTransitionOwner(host).move_cards_simultaneously(
        changes,
        reason=reason,
        log=True,
        tapped=spec.tapped,
        destination_controllers=controllers,
        putting_players=controllers,
        replacement_selections=tuple(replacement_selections),
    )
    reanimated_refs: list[str] = []
    reanimated_object_ids: list[str] = []
    redirected_refs: list[str] = []
    for card in moved:
        if card.zone == "battlefield":
            reanimated_refs.append(card.ref)
            reanimated_object_ids.append(card.object_id)
        else:
            redirected_refs.append(card.ref)
    return CorruptedOpponentReanimateResult(
        controller=actor,
        qualified_opponents=cast_snapshot.qualified_opponents,
        announced_targets=tuple(announced),
        reanimated_refs=tuple(reanimated_refs),
        reanimated_object_ids=tuple(reanimated_object_ids),
        redirected_refs=tuple(redirected_refs),
        fizzled_targets=tuple(fizzled),
        all_targets_illegal=False,
        no_targets_chosen=False,
        cast_snapshot=cast_snapshot,
    )


def node_dependencies(
    effects: Any,
    target_schema: Any,
    cost_schema: Any = None,
) -> tuple[str, ...]:
    """Return required capabilities iff effects/schema match this owner exactly."""
    if cost_schema is not None or not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    try:
        spec = parse_corrupted_opponent_reanimate_effect(effects[0], expected_controller="$controller")
        card_types, threshold, include_self = parse_corrupted_opponent_schema(target_schema)
    except (TypeError, ValueError, KeyError):
        return ()
    if (
        spec.card_types != card_types
        or spec.poison_threshold != threshold
        or spec.include_self_graveyard != include_self
        or spec.tapped
    ):
        return ()
    return DEPENDENCIES


def runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required runtime capabilities for a matching spell program."""
    schema = getattr(program, "target_schema", None)
    deps = getattr(program, "capability_dependencies", ()) or ()
    effects = getattr(program, "effects", ()) or ()
    marked = (
        (isinstance(schema, Mapping) and SCHEMA_FIELD in schema)
        or CAPABILITY in deps
        or any(isinstance(e, Mapping) and FIELD in e for e in effects)
    )
    if not marked:
        return ()
    required = node_dependencies(effects, schema, getattr(program, "cost_schema", None))
    if (
        not required
        or (getattr(program, "event", None), getattr(program, "active_zone", None)) != ("resolve", "stack")
        or not str(getattr(program, "ability_id", "")).startswith("spell:")
        or getattr(program, "event_condition", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "handlers", ())
    ):
        raise ValueError(
            "Corrupted opponent graveyard reanimate requires its exact resolving spell program"
        )
    return required


def validate_corrupted_opponent_stack_schema(
    program: Any,
    item: Any,
    schema: Any,
    seats: Sequence[str],
) -> None:
    """Ensure resolving spells and copies preserve their cast-time poison snapshot roles."""
    template = getattr(program, "target_schema", None)
    if not (isinstance(template, Mapping) and SCHEMA_FIELD in template):
        if isinstance(schema, Mapping) and (SCHEMA_FIELD in schema or SNAPSHOT_FIELD in schema):
            raise ValueError("A corrupted opponent target override requires its original spell")
        return
    if (
        getattr(item, "kind", None) not in {"spell", "spell_copy"}
        or not is_corrupted_opponent_schema(template)
        or "target_schema_override" not in item.context
        or not isinstance(schema, Mapping)
    ):
        raise ValueError("Missing original corrupted opponent graveyard roles")
    raw_snapshot = schema.get(SNAPSHOT_FIELD)
    snapshot = CorruptedCastSnapshot.from_dict(raw_snapshot)
    card_types, threshold, include_self = parse_corrupted_opponent_schema(template)
    if snapshot.poison_threshold != threshold:
        raise ValueError("Changed corrupted poison threshold on stack item")
    if snapshot.controller not in seats or any(s not in seats for s in snapshot.qualified_opponents):
        raise ValueError("Corrupted snapshot references unknown seat")
    expected = {
        "globally_distinct": True,
        "groups": _concrete_groups_for_snapshot(
            card_types=card_types,
            include_self_graveyard=include_self,
            snapshot=snapshot,
        ),
        SNAPSHOT_FIELD: snapshot.to_dict(),
    }
    if (
        stable_json(thaw_value(schema)) != stable_json(expected)
        or stable_json(thaw_value(item.context["target_schema_override"])) != stable_json(expected)
    ):
        raise ValueError("Changed corrupted opponent graveyard roles on stack")
    groups = item.context.get("target_groups")
    snapshots = item.context.get("target_snapshots")
    if not isinstance(groups, Mapping) or not isinstance(snapshots, Mapping):
        raise ValueError("Missing announced corrupted graveyard targets")
    expected_ids = {group["id"]: group["owner_seat"] for group in expected["groups"]}
    if set(groups) - set(expected_ids):
        raise ValueError("Unexpected target group in corrupted stack item")
    announced: list[str] = []
    for group_id, owner_seat in expected_ids.items():
        chosen = groups.get(group_id, ())
        if not isinstance(chosen, (tuple, list)) or len(chosen) > 1:
            raise ValueError("At most one target may be announced per corrupted graveyard group")
        for ref in chosen:
            snap = snapshots.get(ref) if type(ref) is str else None
            if (
                not isinstance(snap, Mapping)
                or snap.get("owner") != owner_seat
                or snap.get("zone") != "graveyard"
                or snap.get("ref") != ref
                or snap.get("category") != "card"
                or "stack_id" in snap
                or type(snap.get("object_id")) is not str
                or not snap["object_id"]
                or type(snap.get("zone_change_counter")) is not int
                or snap["zone_change_counter"] < 0
            ):
                raise ValueError("Changed corrupted graveyard target snapshot")
            announced.append(ref)
    if (
        len(set(announced)) != len(announced)
        or set(snapshots) != set(announced)
        or len(item.targets) != len(announced)
        or any(
            now != original and not (now is None and item.context.get("targets_revalidated") is True)
            for now, original in zip(item.targets, announced)
        )
    ):
        raise ValueError("Changed corrupted graveyard target slots")


__all__ = [
    "CAPABILITY",
    "CorruptedCastSnapshot",
    "CorruptedOpponentReanimateResult",
    "CorruptedOpponentReanimateSpec",
    "DEFAULT_POISON_THRESHOLD",
    "DEPENDENCIES",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "SCHEMA_FIELD",
    "SELF_GROUP_ID",
    "SNAPSHOT_FIELD",
    "SPEC_FIELD",
    "SUPPORTED_CARD_TYPES",
    "TEMPLATE",
    "VERSION",
    "active_opponents_for",
    "bind_corrupted_opponent_target_schema",
    "capture_corrupted_opponents_at_cast",
    "corrupted_opponent_reanimate_effect",
    "corrupted_opponent_target_schema",
    "is_corrupted_opponent_schema",
    "node_dependencies",
    "parse_corrupted_opponent_reanimate_effect",
    "parse_corrupted_opponent_schema",
    "player_poison_counters",
    "resolve_corrupted_opponent_reanimate",
    "runtime_dependencies",
    "validate_corrupted_opponent_stack_schema",
    "validate_corrupted_opponent_target_selection",
]
