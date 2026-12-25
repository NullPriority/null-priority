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
