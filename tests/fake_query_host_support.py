"""Shared fake/stub query, logging host, and combat host helpers for tests."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from contextlib import nullcontext
from types import SimpleNamespace
from typing import Any

from quorune.model import Event


def filter_query_rows(
    rows: Iterable[Any],
    *,
    zones: tuple[str, ...] = (),
    controller: str | None = None,
    owner: str | None = None,
    default_zone: str | None = None,
) -> list[Any]:
    """Filter row objects by zone, controller, and owner."""
    out: list[Any] = []
    for row in rows:
        zone = getattr(row, "zone", default_zone)
        if zones and zone not in zones:
            continue
        if controller is not None and getattr(row, "controller", None) != controller:
            continue
        if owner is not None and getattr(row, "owner", None) != owner:
            continue
        out.append(row)
    return out


class RowsQueryStub:
    """Reusable query stub backed by an explicit sequence of rows."""

    def __init__(
        self,
        rows: Iterable[Any] = (),
        *,
        active_seats: tuple[str, ...] = ("A", "B"),
        default_zone: str | None = None,
        return_tuple: bool = False,
    ) -> None:
        self._rows = list(rows)
        self.active_seats = active_seats
        self._default_zone = default_zone
        self._return_tuple = return_tuple

    def objects(
        self,
        *,
        zones: tuple[str, ...] = (),
        controller: str | None = None,
        owner: str | None = None,
    ) -> Any:
        rows = filter_query_rows(
            self._rows,
            zones=zones,
            controller=controller,
            owner=owner,
            default_zone=self._default_zone,
        )
        return tuple(rows) if self._return_tuple else rows

    def battlefield_objects(self, controller: str | None = None) -> tuple[Any, ...]:
        return tuple(
            filter_query_rows(
                self._rows,
                zones=("battlefield",),
                controller=controller,
                default_zone=self._default_zone,
            )
        )

    def object(self, ref: str, *, zones: tuple[str, ...] = ("battlefield",)) -> Any | None:
        for row in self.objects(zones=zones):
            if getattr(row, "ref", None) == ref:
                return row
        return None


class EngineQueryStub:
    """Reusable query stub backed by an engine's ``state.cards`` mapping."""

    def __init__(
        self,
        engine: Any,
        *,
        row_factory: Callable[[Any], Any] | None = None,
        default_zones: tuple[str, ...] = (),
    ) -> None:
        self._engine = engine
        self.state = engine.state
        self.card_db = getattr(engine, "card_db", None)
        self._row_factory = row_factory or self._default_row
        self._default_zones = default_zones

    @staticmethod
    def _default_row(card: Any) -> Any:
        return card

    @property
    def active_seats(self) -> tuple[str, ...]:
        players = getattr(self.state, "players", {})
        return tuple(
            seat
            for seat in getattr(self.state, "turn_order", ())
            if getattr(players.get(seat), "in_game", True)
        )

    @property
    def apnap_order(self) -> tuple[str, ...]:
        return tuple(getattr(self.state, "turn_order", ()))

    def objects(
        self,
        *,
        zones: tuple[str, ...] | None = None,
        controller: str | None = None,
        owner: str | None = None,
    ) -> list[Any]:
        active_zones = self._default_zones if zones is None else zones
        cards = filter_query_rows(
            self.state.cards.values(),
            zones=active_zones,
            controller=controller,
            owner=owner,
        )
        return [self._row_factory(card) for card in cards]

    def object(self, ref: str, *, zones: tuple[str, ...] = ()) -> Any | None:
        card = self.state.cards.get(ref)
        if card is None:
            return None
        if zones and card.zone not in zones:
            return None
        return self._row_factory(card)


class TupleLogHost:
    """Minimal host capturing ``_log(...)`` calls as 4-tuples."""

    def __init__(
        self,
        state: Any,
        card_db: Any = None,
        *,
        active_player: str | None = None,
    ) -> None:
        self.state = state
        self.card_db = card_db
        if active_player is not None:
            self.active_player = active_player
        self.logs: list[tuple[str, str, str, dict[str, Any]]] = []
        self.logged = self.logs

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.logs.append((actor, code, summary, dict(details)))


class EventLogHost:
    """Minimal host appending ``Event`` records to ``state.events`` on ``_log``."""

    def __init__(
        self,
        state: Any,
        card_db: Any = None,
        *,
        revision_mode: str = "state",
        active_player_override: str | None = None,
        actor_as_active_player: bool = False,
        phase_override: str | None = None,
        step_override: str | None = None,
    ) -> None:
        self.state = state
        self.card_db = card_db
        self._revision_mode = revision_mode
        self._active_player_override = active_player_override
        self._actor_as_active_player = actor_as_active_player
        self._phase_override = phase_override
        self._step_override = step_override

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        next_id = len(self.state.events) + 1
        if self._revision_mode == "zero":
            revision = 0
        elif self._revision_mode == "count":
            revision = next_id
        else:
            revision = self.state.revision
        if self._actor_as_active_player:
            active_player = actor
        elif self._active_player_override is not None:
            active_player = self._active_player_override
        else:
            active_player = self.state.active_player
        self.state.events.append(
            Event(
                event_id=next_id,
                revision=revision,
                turn_sequence=self.state.turn_sequence,
                active_player=active_player,
                phase=self._phase_override if self._phase_override is not None else self.state.phase,
                step=self._step_override if self._step_override is not None else self.state.step,
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_type_parts_fn(
    types_by_id: dict[str, tuple[str, ...]],
    known_types: tuple[str, ...],
) -> Callable[[Any], tuple[set[str], set[str], set[str]]]:
    def _type_parts(card_or_line: Any) -> tuple[set[str], set[str], set[str]]:
        if isinstance(card_or_line, str):
            line = card_or_line.lower()
            return {t for t in known_types if t in line}, set(), set()
        return set(types_by_id.get(card_or_line.object_id, ("creature",))), set(), set()

    return _type_parts


def build_combat_host(
    cards: dict[str, Any],
    combat: Any,
    *,
    phase: str = "combat",
    step: str = "declare_attackers",
    active_player: str = "A",
    seats: tuple[str, ...] = ("A", "B", "C"),
    active_seats: tuple[str, ...] | None = None,
    types_by_id: dict[str, tuple[str, ...]] | None = None,
    known_types: tuple[str, ...] = ("creature", "planeswalker", "battle", "artifact", "enchantment", "land"),
    attack_targets: dict[str, dict[str, Any]] | None = None,
    include_battlefield_zone: bool = True,
    extra_zones: dict[str, Any] | None = None,
    player_extra: dict[str, Any] | None = None,
    state_extra: dict[str, Any] | None = None,
    event_sources_all_cards: bool = False,
    copy_event_ctx: bool = False,
    next_ref_fn: Callable[[str], str] | None = None,
    events: list[tuple[str, dict[str, Any]]] | None = None,
    dispatch_fn: Callable[..., Any] | None = None,
) -> SimpleNamespace:
    """Build a lightweight ``SimpleNamespace`` combat host shared across combat rule tests."""
    live = seats if active_seats is None else active_seats
    types_map = types_by_id or {}
    targets_map = attack_targets or {}
    recorded_events = events if events is not None else []
    _type_parts = _make_type_parts_fn(types_map, known_types)

    def _effective_card_data(card: Any) -> dict[str, Any]:
        card_types = types_map.get(card.object_id, ("creature",))
        return {"type_line": " ".join(t.title() for t in card_types), "ability_fragments": ()}

    def _default_dispatch(name: str, ctx: dict[str, Any], **_kw: Any) -> list[Any]:
        recorded_events.append((name, dict(ctx) if copy_event_ctx else ctx))
        return []

    players = {}
    for seat in seats:
        bf = (
            [oid for oid, card in cards.items() if card.zone == "battlefield" and card.controller == seat]
            if include_battlefield_zone
            else []
        )
        zones: dict[str, Any] = {"battlefield": bf, "command": []}
        if extra_zones:
            zones.update({k: list(v) if isinstance(v, list) else v for k, v in extra_zones.items()})
        p_kwargs: dict[str, Any] = {"in_game": seat in live, "team": None, "zones": zones}
        if player_extra:
            p_kwargs.update(player_extra)
        players[seat] = SimpleNamespace(**p_kwargs)

    state_kwargs: dict[str, Any] = {
        "phase": phase,
        "step": step,
        "active_player": active_player,
        "turn_sequence": 1,
        "priority_epoch": 1,
        "turn_order": list(seats),
        "players": players,
        "cards": cards,
        "combat": combat,
        "teams": None,
    }
    if state_extra:
        state_kwargs.update(state_extra)

    return SimpleNamespace(
        state=SimpleNamespace(**state_kwargs),
        active_seats=live,
        seats=seats,
        _type_parts=_type_parts,
        _effective_type_parts=_type_parts,
        _effective_card_data=_effective_card_data,
        _attack_target_details=lambda _actor, ref: targets_map.get(ref),
        _defending_player_for_attacker=lambda _oid, target: (
            target if target in live else targets_map.get(target, {}).get("defending_player")
        ),
        _combat_damage_target_exists=lambda target, attacker_id=None: (
            target in live or any(card.ref == target and card.zone == "battlefield" for card in cards.values())
        ),
        _semantic_event_sources=(
            (lambda zones=None: tuple(cards.values()))
            if event_sources_all_cards
            else (lambda zones=None: ())
        ),
        _dispatch_semantic_event=dispatch_fn or _default_dispatch,
        _next_ref=next_ref_fn or (lambda prefix: f"{prefix}:1"),
        _stable_runtime_id=lambda kind, ref: f"{kind}:{ref}",
        _recorded_events=recorded_events,
        transaction=lambda: nullcontext(),
    )


class RecordingCardHost:
    """Reusable minimal test host with configurable log/event recording and card lookup.

    Subclasses can override ``_effective_card_data`` or ``_type_parts`` when they need
    custom record shaping, or inherit the default implementations backed by ``state``,
    ``card_db``, or a ``records`` mapping.
    """

    def __init__(
        self,
        state: Any,
        *,
        card_db: Any = None,
        active_seats: Iterable[str] | None = None,
        records: dict[str, Any] | None = None,
        log_mode: str = "tuple",
        log_attr: str = "logs",
        log_to_state_events: bool = False,
        delegate_card_data_to_state: bool = False,
        copy_details: bool = True,
    ) -> None:
        self.state = state
        self.card_db = card_db
        if active_seats is not None:
            self.active_seats: Any = tuple(active_seats)
        self._records = records
        self._log_mode = log_mode
        self._log_to_state_events = log_to_state_events
        self._delegate_card_data_to_state = delegate_card_data_to_state
        self._copy_details = copy_details
        self._log_target_attr = log_attr
        if not log_to_state_events:
            setattr(self, log_attr, [])

    def _append_log_entry(self, entry: Any) -> None:
        if self._log_to_state_events:
            self.state.events.append(entry)
        else:
            getattr(self, self._log_target_attr).append(entry)

    def _log(
        self,
        actor: Any,
        code: str,
        summary: str,
        details: dict[str, Any] | None = None,
        **_kw: Any,
    ) -> None:
        payload = dict(details or {}) if self._copy_details else ({} if details is None else details)
        if self._log_mode == "dict":
            entry: Any = {"actor": actor, "code": code, "summary": summary, "details": payload}
        elif self._log_mode == "seat_dict":
            entry = {"seat": actor, "event": code, "message": summary, "payload": payload}
        elif self._log_mode == "kind_dict":
            entry = {"actor": actor, "kind": code, "message": summary, "payload": payload}
        else:
            entry = (actor, code, summary, payload)
        self._append_log_entry(entry)

    def _effective_card_data(self, card: Any, *, maximum_layer: Any = None) -> Any:
        del maximum_layer
        if self._delegate_card_data_to_state:
            return self.state._effective_card_data(card)
        if self._records is not None:
            name = getattr(card, "printed_name", getattr(card, "name", ""))
            return self._records.get(name)
        annotations = getattr(card, "annotations", None) or {}
        name = getattr(card, "printed_name", getattr(card, "name", ""))
        type_line = str(annotations.get("type_line") or getattr(card, "type_line", ""))
        data: dict[str, Any] = {"name": name, "type_line": type_line}
        for key in ("power", "toughness", "colors", "keywords", "mana_cost", "mana_value"):
            if hasattr(card, key):
                data[key] = getattr(card, key)
        return data

    def _type_parts(self, type_line: str) -> tuple[Any, Any, Any]:
        if self._delegate_card_data_to_state and hasattr(self.state, "_type_parts"):
            return self.state._type_parts(type_line)
        from quorune.characteristic_evaluation import type_parts

        return type_parts(str(type_line or ""))

