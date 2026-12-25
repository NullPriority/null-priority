"""Reusable minimal event-sink doubles for isolated unit tests."""

from __future__ import annotations

import random
from typing import Any

from fixture_event_log import (
    append_current_state_event,
    append_fallback_state_event,
    append_numbered_main_phase_event,
)


def _resolve_event_type() -> type[Any]:
    from quorune.model import Event

    return Event


class FakeEventSink:
    """Base test double exposing ``state`` and optional ``card_db``."""

    def __init__(self, state: Any, card_db: Any = None) -> None:
        self.state = state
        self.card_db = card_db


class CurrentStateEventSink(FakeEventSink):
    """Sink appending ``Event`` records from current state fields with revision 0."""

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        append_current_state_event(
            self, actor, code, summary, details, _resolve_event_type
        )


class FallbackStateEventSink(FakeEventSink):
    """Sink appending ``main1``/``main1`` ``Event`` records with coerced state fields."""

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        append_fallback_state_event(
            self, actor, code, summary, details, _resolve_event_type
        )


class NumberedMainPhaseEventSink(FakeEventSink):
    """Sink appending ``main1``/``main`` ``Event`` records with sequential revision."""

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        append_numbered_main_phase_event(
            self, actor, code, summary, details, _resolve_event_type
        )


class StateRevisionEventSink(FakeEventSink):
    """Sink appending ``Event`` records copying ``state.revision`` and current fields."""

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        event_cls = _resolve_event_type()
        self.state.events.append(
            event_cls(
                event_id=len(self.state.events) + 1,
                revision=self.state.revision,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.active_player,
                phase=self.state.phase,
                step=self.state.step,
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


class IndexedStateEventSink(FakeEventSink):
    """Sink appending ``Event`` records with ``event_id == revision == len + 1``."""

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        event_cls = _resolve_event_type()
        event_id = len(self.state.events) + 1
        self.state.events.append(
            event_cls(
                event_id=event_id,
                revision=event_id,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.active_player,
                phase=self.state.phase,
                step=self.state.step,
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


class FakeTupleLogSink(FakeEventSink):
    """Base sink capturing ``(actor, code, summary, dict(details))`` tuples."""

    _log_attr: str = "logs"

    def __init__(self, state: Any, card_db: Any = None) -> None:
        super().__init__(state, card_db)
        setattr(self, self._log_attr, [])

    def _log(
        self,
        actor: str,
        code: str,
        summary: str,
        details: dict[str, Any],
        **_kw: Any,
    ) -> None:
        getattr(self, self._log_attr).append((actor, code, summary, dict(details)))


class FakeLogsSink(FakeTupleLogSink):
    """Tuple-log sink storing entries in ``self.logs``."""

    _log_attr = "logs"


class FakeLoggedSink(FakeTupleLogSink):
    """Tuple-log sink storing entries in ``self.logged``."""

    _log_attr = "logged"


class FakeSeededLoggedSink(FakeLoggedSink):
    """Tuple-log sink exposing a deterministic ``self.rng`` and ``self.logged``."""

    def __init__(self, state: Any, card_db: Any, *, seed: int = 42) -> None:
        super().__init__(state, card_db)
        self.rng = random.Random(seed)


class FakeEventsLoggedSink(FakeTupleLogSink):
    """Tuple-log sink storing entries in ``self.events_logged``."""

    _log_attr = "events_logged"


class ConfigurableEventSink(FakeEventSink):
    """Declarative sink appending ``Event`` records with configurable field rules."""

    _counter_attr: str | None = None
    _counter_start: int = 0
    _counter_from_events: bool = False
    _event_id_prefix: str | None = None
    _revision_mode: str = "event_id"
    _turn_seq_mode: str = "state"
    _active_player_mode: str = "state"
    _phase: str | None = None
    _step: str | None = None
    _phase_fallback: str | None = None
    _step_fallback: str | None = None
    _getattr_phase_step: bool = False
    _copy_details: bool = True
    _include_visibility: bool = False
    _also_log_attr: str | None = None
    _return_event: bool = False
    _seed_default: int | None = None

    def __init__(self, state: Any, card_db: Any = None, **kwargs: Any) -> None:
        seed = kwargs.pop("seed", self._seed_default)
        if kwargs:
            unexpected = ", ".join(sorted(kwargs))
            raise TypeError(f"Unexpected keyword argument(s): {unexpected}")
        super().__init__(state, card_db)
        if self._counter_attr is not None:
            initial = (
                len(state.events) + 1
                if self._counter_from_events
                else self._counter_start
            )
            setattr(self, self._counter_attr, initial)
        if self._revision_mode == "self_rev":
            self._revision = 0
        if self._also_log_attr is not None:
            setattr(self, self._also_log_attr, [])
        if seed is not None:
            self.rng = random.Random(seed)

    def _allocate_event_id(self, events: list[Any]) -> int:
        if self._counter_attr is None:
            return len(events) + 1
        current = getattr(self, self._counter_attr)
        if self._counter_start == 0 and not self._counter_from_events:
            current += 1
            setattr(self, self._counter_attr, current)
            return current
        setattr(self, self._counter_attr, current + 1)
        return current

    def _resolve_revision(self, event_num: int) -> int:
        mode = self._revision_mode
        if mode == "event_id":
            return event_num
        if mode == "state":
            return self.state.revision
        if mode == "state_inc":
            self.state.revision += 1
            return self.state.revision
        if mode == "state_getattr":
            return int(getattr(self.state, "revision", 0) or 0)
        if mode == "zero":
            return 0
        if mode == "self_rev":
            self._revision += 1
            return self._revision
        raise ValueError(f"Unknown revision mode: {mode!r}")

    def _resolve_turn_sequence(self) -> int:
        mode = self._turn_seq_mode
        if mode == "state":
            return self.state.turn_sequence
        if mode == "state_getattr_0":
            return int(getattr(self.state, "turn_sequence", 0) or 0)
        if mode == "state_getattr_1":
            return int(getattr(self.state, "turn_sequence", 1) or 1)
        if mode == "history":
            return self.state.turn_history.turn_sequence
        if mode == "self":
            return self.turn_sequence
        if mode == "one":
            return 1
        raise ValueError(f"Unknown turn_sequence mode: {mode!r}")

    def _resolve_active_player(self, actor: str) -> str:
        mode = self._active_player_mode
        if mode == "state":
            return self.state.active_player
        if mode == "state_or_actor":
            return self.state.active_player or actor
        if mode == "state_getattr_actor":
            return str(getattr(self.state, "active_player", actor) or actor)
        if mode == "actor":
            return actor
        if mode == "first_seat":
            return self.state.turn_order[0]
        if mode == "current_turn":
            return self.state.current_turn.active_player if self.state.current_turn else ""
        if mode == "p1":
            return "p1"
        raise ValueError(f"Unknown active_player mode: {mode!r}")

    def _resolve_phase_step(self) -> tuple[str, str]:
        if self._phase is not None:
            phase = self._phase
        elif self._getattr_phase_step:
            fb = self._phase_fallback or ""
            phase = str(getattr(self.state, "phase", fb) or fb)
        elif self._phase_fallback is not None:
            phase = self.state.phase or self._phase_fallback
        else:
            phase = self.state.phase
        if self._step is not None:
            step = self._step
        elif self._getattr_phase_step:
            fb = self._step_fallback or ""
            step = str(getattr(self.state, "step", fb) or fb)
        elif self._step_fallback is not None:
            step = self.state.step or self._step_fallback
        else:
            step = self.state.step
        return phase, step

    def _build_event(
        self,
        event_num: int,
        actor: str,
        code: str,
        summary: str,
        details: dict[str, Any],
    ) -> Any:
        event_cls = _resolve_event_type()
        event_id: Any = (
            f"{self._event_id_prefix}{event_num}"
            if self._event_id_prefix
            else event_num
        )
        phase, step = self._resolve_phase_step()
        kwargs: dict[str, Any] = {
            "event_id": event_id,
            "revision": self._resolve_revision(event_num),
            "turn_sequence": self._resolve_turn_sequence(),
            "active_player": self._resolve_active_player(actor),
            "phase": phase,
            "step": step,
            "actor": actor,
            "code": code,
            "summary": summary,
            "details": dict(details) if self._copy_details else details,
        }
        if self._include_visibility:
            kwargs["visibility"] = list(self.state.turn_order)
        return event_cls(**kwargs)

    def _log(
        self,
        actor: str,
        code: str,
        summary: str,
        details: dict[str, Any],
        **_kwargs: Any,
    ) -> Any:
        if self._also_log_attr is not None:
            getattr(self, self._also_log_attr).append((actor, code, summary, dict(details)))
        events = self.state.events
        event_num = self._allocate_event_id(events)
        ev = self._build_event(event_num, actor, code, summary, details)
        events.append(ev)
        if self._return_event:
            return ev
        return None


class FakeDictLogSink:
    """Sink exposing ``self.events = state.events`` and dict-appending ``log(...)``."""

    _copy_details: bool = True

    def __init__(self, state: Any) -> None:
        self.state = state
        self.events = state.events

    def log(
        self,
        actor: str,
        kind: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        payload = dict(details or {}) if self._copy_details else (details or {})
        self.events.append(
            {"actor": actor, "kind": kind, "message": message, "details": payload}
        )


class FakeStateDictEventSink(FakeEventSink):
    """Sink appending ``{actor, code, summary, details}`` dicts to ``state.events``."""

    def _log(
        self,
        actor: str,
        code: str,
        summary: str,
        details: dict[str, Any],
    ) -> None:
        self.state.events.append(
            {"actor": actor, "code": code, "summary": summary, "details": dict(details)}
        )


class FakeDualTupleAndDictEventSink(FakeStateDictEventSink):
    """Sink recording tuples in ``self.logs`` and dicts in ``self.state.events``."""

    def __init__(self, state: Any) -> None:
        super().__init__(state)
        self.logs: list[tuple[str, str, str, dict[str, Any]]] = []

    def _log(
        self,
        actor: str,
        code: str,
        summary: str,
        details: dict[str, Any],
    ) -> None:
        self.logs.append((actor, code, summary, dict(details)))
        super()._log(actor, code, summary, details)


class FakeStageBGameStateSink(ConfigurableEventSink):
    """Lightweight engine-shaped sink owning a fresh ``GameState`` for Stage B tests."""

    _game_id: str = "test-stage-b"
    _default_seats: tuple[str, ...] = ("p1", "p2")
    _default_seed: int = 1
    _default_oracle_from_ref: bool = False
    _phase = "main"
    _step = "main_1"
    _event_id_prefix = "ev_"

    def __init__(self, seats: tuple[str, ...] | None = None) -> None:
        from quorune.model import GameConfig, GameState, PlayerState, TurnHistory

        use_seats = self._default_seats if seats is None else seats
        players = {
            seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in use_seats
        }
        for p in players.values():
            p.life = 40
            p.zones = {
                "library": [],
                "hand": [],
                "battlefield": [],
                "graveyard": [],
                "exile": [],
                "command": [],
            }
        state = GameState(
            game_id=self._game_id,
            config=GameConfig(seed=self._default_seed),
            players=players,
            cards={},
            deck_names={seat: f"{seat}-deck" for seat in use_seats},
            commander_oracle_ids={seat: [] for seat in use_seats},
            turn_order=list(use_seats),
            active_player=use_seats[0],
            current_turn=None,
            last_normal_turn_player=None,
            turn_sequence=1,
            stack=[],
            events=[],
            annotations=[],
            turn_history=TurnHistory(schema_version=1),
        )
        super().__init__(state, None)
        self.actor = use_seats[0]

    def add_card(
        self,
        *,
        object_id: str,
        ref: str,
        name: str,
        type_line: str,
        zone: str,
        owner: str,
        controller: str | None = None,
        oracle_id: str = "",
        power: str | None = None,
        toughness: str | None = None,
        mana_cost: str = "",
        mana_value: int | None = None,
    ) -> Any:
        from quorune.model import CardInstance

        ctrl = controller or owner
        resolved_oracle = (
            (oracle_id or f"oracle-{ref}")
            if self._default_oracle_from_ref
            else oracle_id
        )
        card = CardInstance(
            object_id=object_id,
            ref=ref,
            oracle_id=resolved_oracle,
            printed_name=name,
            marked_damage=0,
            annotations={
                "type_line": type_line,
                "power": power,
                "toughness": toughness,
                "mana_cost": mana_cost,
                "mana_value": mana_value,
            },
            zone=zone,
            owner=owner,
            controller=ctrl,
        )
        self.state.cards[object_id] = card
        zone_owner = owner if zone != "battlefield" else ctrl
        self.state.players[zone_owner].zones.setdefault(zone, []).append(object_id)
        return card

    def _effective_card_data(self, card: Any) -> dict[str, Any]:
        ann = card.annotations if isinstance(card.annotations, dict) else {}
        return {
            "name": card.printed_name,
            "type_line": ann.get("type_line", ""),
            "power": ann.get("power"),
            "toughness": ann.get("toughness"),
            "mana_cost": ann.get("mana_cost", ""),
            "mana_value": ann.get("mana_value"),
            "keywords": list(ann.get("keywords", ())),
            "colors": list(ann.get("colors", ())),
        }
