"""Turn-start ranges shared by effect reads, recipients and replacements."""

from __future__ import annotations

from dataclasses import dataclass, replace
import hashlib
import json
from enum import Enum
from typing import Any


class InfluenceError(ValueError):
    """A turn-start range or a reference into it is malformed."""


class EffectOrigin(Enum):
    ORDINARY = "ordinary"
    RESTART = "restart"
    PLANAR = "planar"

    @classmethod
    def from_types(cls, types: tuple[str, ...]) -> EffectOrigin:
        if not isinstance(types, (tuple, list, set, frozenset)) or any(
                type(kind) is not str or not kind.strip() for kind in types):
            raise InfluenceError("Malformed planar source types")
        return cls.PLANAR if {"plane", "phenomenon"}.intersection(types) else cls.ORDINARY


@dataclass(frozen=True, slots=True)
class EffectCause:
    """The resolving ability can instruct a different source to act."""

    controller: str
    origin: EffectOrigin

    @staticmethod
    def public_origin(host, card, zone):
        if (zone != "command" or card.face_down or card.object_kind != "card"
                or getattr(card, "phased_out", False)):
            return EffectOrigin.ORDINARY
        record = host.card_record(card)
        if record is None:
            return EffectOrigin.ORDINARY
        types, _, _ = host._type_parts(record.type_line)
        return EffectOrigin.from_types(tuple(kind.lower() for kind in types))

    @classmethod
    def read(cls, state, controller, zone, types, object_id, *, host=None):
        item = next((frame for frame in reversed(getattr(state, "stack", ()))
                     if frame.context.get("currently_resolving")), None)
        if item is not None:
            from ..damage_source import DamageSourceSnapshot
            from .stack_damage_sources import SOURCE_DAMAGE_CONTEXT

            controller = item.controller
            saved = item.context.get(SOURCE_DAMAGE_CONTEXT)
            if saved is not None:
                source = DamageSourceSnapshot.from_dict(dict(saved))
                expected = item.context.get("source_logical_object_id")
                if (source.object_id != (item.source_object_id or item.card_object_id)
                        or (expected is not None and source.logical_object_id != expected)):
                    raise InfluenceError("Stale damage ability origin")
                zone, types = source.zone, source.types
            elif (host is not None and item.context.get("source_zone") == "command"
                  and item.context.get("source_logical_object_id")
                  and getattr(getattr(state, "influence_snapshot", None), "planechase", False)):
                # A non-damage trigger can instruct another object to act.
                # Only its original public command incarnation can grant range.
                oid = item.source_object_id or item.card_object_id
                card = state.cards.get(oid)
                if (card is None or card.object_id != oid or card.zone != "command"
                        or card.logical_object_id != item.context["source_logical_object_id"]):
                    return cls(controller, EffectOrigin.ORDINARY)
                return cls(controller, cls.public_origin(host, card, card.zone))
            elif not object_id or object_id != (item.source_object_id or item.card_object_id):
                zone, types = None, ()
        origin = EffectOrigin.from_types(types) if zone == "command" else EffectOrigin.ORDINARY
        return cls(controller, origin)


# Preserve the original name for damage proposal consumers.
DamageCause = EffectCause


@dataclass(frozen=True, slots=True)
class InfluenceSnapshot:
    """Freeze clockwise seating and per-seat radii once, before turn actions.

    A departed seat remains in this ring until the next turn. Consumers
    separately intersect the ring with live players or current objects.
    """

    seats: tuple[str, ...]
    radii: tuple[int, ...]
    planechase: bool = False
    grand_melee: bool = False
    turn_marker: str | None = None
    turn_version: int | None = None

    def marker(self, entry, sequence: int) -> str:
        """Detect mixed checkpoint fields, including a previous turn's larger ring."""
        if (entry is None or type(entry.turn_id) is not str or not entry.turn_id.strip()
                or type(sequence) is not int or sequence < 1):
            raise InfluenceError("Invalid range turn identity")
        payload = [entry.turn_id, entry.player, sequence, self.seats, self.radii,
                   self.planechase, self.grand_melee]
        return hashlib.sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()

    def validate_turn(self, state):
        if self.turn_version is not None and (
                type(self.turn_version) is not int or self.turn_version != 1 or self.turn_marker is None):
            raise InfluenceError("Missing or unsupported influence turn marker")
        if self.turn_marker is not None and self.turn_marker != self.marker(
                state.current_turn, state.turn_sequence):
            raise InfluenceError("Stale influence turn marker")

    def __post_init__(self) -> None:
        if (type(self.seats) is not tuple or not self.seats
                or any(type(s) is not str or (not s or s != s.strip()) for s in self.seats)
                or len(set(self.seats)) != len(self.seats)
                or type(self.radii) is not tuple or len(self.radii) != len(self.seats)
                or any(type(n) is not int or n < 0 for n in self.radii)
                or type(self.planechase) is not bool or type(self.grand_melee) is not bool):
            raise InfluenceError("Invalid turn-start influence snapshot")

    def _position(self, seat: str) -> int:
        if type(seat) is not str or seat not in self.seats:
            raise InfluenceError("Seat missing from turn-start influence snapshot")
        return self.seats.index(seat)

    def reaches(self, controller: str, seat: str) -> bool:
        start = self._position(controller)
        distance = abs(self._position(seat) - start)
        return min(distance, len(self.seats) - distance) <= self.radii[start]

    def scope(self, controller: str, origin: EffectOrigin = EffectOrigin.ORDINARY) -> tuple[str, ...]:
        self._position(controller)
        if not isinstance(origin, EffectOrigin):
            raise InfluenceError("Unknown effect origin")
        if origin is EffectOrigin.RESTART or (
                origin is EffectOrigin.PLANAR and self.planechase and not self.grand_melee):
            return self.seats
        return tuple(seat for seat in self.seats if self.reaches(controller, seat))

    def participants(self, controller: str, active: tuple[str, ...],
                     origin: EffectOrigin = EffectOrigin.ORDINARY) -> tuple[str, ...]:
        if (type(active) is not tuple or any(type(seat) is not str for seat in active)
                or len(set(active)) != len(active)):
            raise InfluenceError("Expected ordered unique active seats")
        reached = self.scope(controller, origin)
        for seat in active:
            self._position(seat)
        return tuple(seat for seat in active if seat in reached)


def influence_snapshot(state: object) -> InfluenceSnapshot | None:
    snapshot = getattr(state, "influence_snapshot", None)
    config = getattr(state, "config", None)
    if snapshot is not None and type(snapshot) is not InfluenceSnapshot:
        raise InfluenceError("Expected typed influence snapshot")
    if snapshot is not None:
        snapshot.validate_turn(state)
    spec = getattr(config, "multiplayer", None)
    if spec is not None:
        from .variant_spec import VariantSpec

        if type(spec) is not VariantSpec:
            raise InfluenceError("Expected sealed multiplayer options")
        if snapshot is None and getattr(state, "current_turn", False) is None and hasattr(state, "active_seats"):
            return turn_range(state)
        # Departures change the live roster, never this turn's distance.
        try:
            expected = spec.turn_start(spec.seats if snapshot is None else snapshot.seats).influence
        except ValueError as exc:
            raise InfluenceError("Unknown turn-start seating") from exc
        if snapshot is None:
            if expected is not None:
                raise InfluenceError("Missing multiplayer turn range")
        elif (expected is None or expected.seats != snapshot.seats
              or snapshot.planechase != (getattr(config, "format_name", None) == "planechase")
              or (hasattr(state, "active_seats") and not set(state.active_seats()) <= set(snapshot.seats))
              or expected.radii != snapshot.radii or expected.grand_melee != snapshot.grand_melee):
            raise InfluenceError("Multiplayer turn range disagrees with setup")
    else:
        radius = getattr(config, "range_of_influence", None)
        if radius is not None and (
            type(radius) is not int or radius < 0 or snapshot is None
            or any(n != radius for n in snapshot.radii)
        ):
            raise InfluenceError("Limited influence requires a matching turn-start snapshot")
        if snapshot is not None and callable(getattr(state, "active_seats", None)):
            if not set(state.active_seats()) <= set(snapshot.seats):
                raise InfluenceError("Active seat missing from frozen range")
    return snapshot


def object_controller(row):
    """CR 108.4a. Ignore stale permanent control on ordinary cards out of play."""
    if getattr(row, "zone", None) in ("graveyard", "hand", "library", "exile"):
        owner = getattr(row, "owner", None)
        if owner is not None:
            return owner
    return getattr(row, "controller", None)


def in_scope(row: Any, seats: tuple[str, ...] | None) -> bool:
    if seats is None or object_controller(row) in seats:
        return True
    # CardInstance tracks a protector without carrying computed types.
    protector = getattr(row, "battle_protector", None)
    types = getattr(row, "types", getattr(row, "card_types", ("battle",)))
    # A stale protector alone cannot turn a nonbattle into a reachable object.
    return (getattr(row, "zone", "battlefield") == "battlefield"
            and type(protector) is str and protector in seats
            and isinstance(types, (tuple, list, set, frozenset)) and "battle" in types)


def encode_options(spec):
    from .variant_spec import VariantSpec

    if type(spec) is not VariantSpec:
        raise InfluenceError("Expected sealed multiplayer options")
    fields = dict(spec.public_options(), seats=list(spec.seats), teams=list(spec.teams))
    if spec.radii is not None:
        fields["radii"] = list(spec.radii)
    return fields


def decode_options(raw):
    from .variant_spec import Attack, Variant, VariantSpec

    required = {"variant", "attack", "range_of_influence", "deploy", "seats", "teams"}
    if (type(raw) is not dict or set(raw) not in (required, required | {"radii"})
            or any(type(raw[key]) is not list for key in ("seats", "teams", "radii") if key in raw)):
        raise InfluenceError("Invalid multiplayer checkpoint options")
    return VariantSpec(Variant(raw["variant"]), tuple(raw["seats"]), tuple(raw["teams"]),
                       Attack(raw["attack"]), raw["range_of_influence"], raw["deploy"],
                       tuple(raw["radii"]) if "radii" in raw else None)


def turn_range(state, seats=None):
    from .variant_spec import TurnRoster, VariantSpec

    spec = state.config.multiplayer
    from ..model import GameConfig

    if isinstance(state.config, GameConfig):
        state.config.validate_seating(state.turn_order, state.players)
    else:
        if type(spec) is not VariantSpec or set(spec.seats) != set(state.players):
            raise InfluenceError("Multiplayer setup disagrees with players")
        order = tuple(state.turn_order)
        if not order or order[0] not in spec.seats:
            raise InfluenceError("Missing multiplayer turn order")
        start = spec.seats.index(order[0])
        if order != spec.seats[start:] + spec.seats[:start]:
            raise InfluenceError("Multiplayer seat order disagrees with setup")
    live = tuple(state.active_seats())
    frozen = seats is not None
    if not frozen:
        seats = live
    roster = TurnRoster(spec, seats, planechase=state.config.format_name == "planechase")
    if not set(live) <= set(seats) or (frozen and roster.seats != seats):
        raise InfluenceError("Invalid frozen seat order")
    return roster.influence


def begin_range(state, entry):
    snapshot = turn_range(state)
    if snapshot is None:
        return None
    return replace(snapshot, turn_version=1, turn_marker=snapshot.marker(entry, state.turn_sequence + 1))


TURN_VERSION = "influence_turn_version"


def read_turn_version(fields):
    if TURN_VERSION not in fields:
        return None
    if type(fields[TURN_VERSION]) is not int or fields[TURN_VERSION] != 1:
        raise InfluenceError("Unsupported influence turn version")
    return fields[TURN_VERSION]


def turn_version_fields(state):
    snapshot = getattr(state, "influence_snapshot", None)
    if snapshot is None or snapshot.turn_version is None:
        return {}
    snapshot.validate_turn(state)
    return {TURN_VERSION: snapshot.turn_version}


def checkpoint_range(state):
    snapshot = state.influence_snapshot
    if snapshot is None:
        return {}
    snapshot.validate_turn(state)
    fields = {"influence_seats": list(snapshot.seats), **turn_version_fields(state)}
    if snapshot.turn_marker is not None:
        fields["influence_turn_marker"] = snapshot.turn_marker
    return fields


def restore_range(state, data):
    marked = "influence_turn_marker" in data
    version = read_turn_version(data)
    if version is not None and not marked:
        raise InfluenceError("Missing influence turn marker")
    if state.config.multiplayer is None or (marked and "influence_seats" not in data):
        raise InfluenceError("Orphan influence checkpoint")
    # Only membership is historical. Recompute all radii from sealed options.
    if "influence_seats" not in data:
        if state.current_turn is not None and turn_range(state, state.config.multiplayer.seats) is not None:
            raise InfluenceError("Missing frozen turn range")
        return None
    raw = data["influence_seats"]
    if type(raw) is not list or state.current_turn is None:
        raise InfluenceError("Unexpected frozen seat order")
    snapshot = turn_range(state, tuple(raw))
    if snapshot is None or snapshot.seats != tuple(raw):
        raise InfluenceError("Unexpected frozen turn range")
    # Preserve unmarked legacy records verbatim until the next begin_turn.
    if marked:
        marker = data["influence_turn_marker"]
        if type(marker) is not str or type(data.get("turn_sequence")) is not int:
            raise InfluenceError("Malformed influence turn marker")
        snapshot = replace(snapshot, turn_marker=marker, turn_version=version)
        snapshot.validate_turn(state)
    return snapshot
