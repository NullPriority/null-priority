"""Reusable minimal event-sink doubles for isolated unit tests."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
import random
import tempfile
from types import SimpleNamespace
from typing import Any, Iterator, Mapping
from unittest.mock import patch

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

    def draw(self, seat: str, count: int = 1, *, reason: str = "") -> list[str]:
        """Minimal test-double draw moving top library cards into ``hand``."""
        from quorune.semantic_runtime.zone_move_intent import (
            ZoneMoveRequest,
            move_card_in_minimal_state,
        )

        players = getattr(self.state, "players", None)
        if not isinstance(players, Mapping) or seat not in players:
            return []
        zones = getattr(players[seat], "zones", None)
        if not isinstance(zones, Mapping):
            return []
        library = zones.get("library")
        cards = getattr(self.state, "cards", None)
        if not isinstance(library, list) or not isinstance(cards, Mapping):
            return []
        drawn: list[str] = []
        for _ in range(count):
            if not library:
                break
            oid = library[-1]
            card = cards.get(oid)
            if card is None:
                break
            move_card_in_minimal_state(
                self,
                card,
                ZoneMoveRequest(
                    object_id=oid,
                    destination="hand",
                    controller=seat,
                    reason=reason,
                ),
            )
            drawn.append(str(oid))
        return drawn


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


def make_prismatic_piper_fixture_host(
    fixtures_module: Any,
    *,
    include_session_starter: bool = False,
) -> SimpleNamespace:
    """Build a Prismatic Piper Commander draft fixture host and optional session starter."""
    from quorune.deck import CommanderColorDeclaration, DeckDefinition, DeckEntry
    from quorune.designated_construction import IdentitySnapshot
    from quorune.draft import CommanderBuild, Product
    from quorune.rules.variant_setup import prepare_draft
    from quorune.variant_setup import Profile
    from tests.test_draft import SEATS, finish

    host = fixtures_module.Host()
    host.setUp()
    db = host.db
    name = "The Prismatic Piper"
    text = (
        f"If {name} is your commander, choose a color before the game begins. "
        f"{name} is the chosen color."
    )
    record = db.cards[name] = replace(
        db.cards["Lead"], name=name, oracle_id="piper", oracle_text=text
    )
    if include_session_starter:
        db.by_oracle_id = lambda key: next(
            c for c in db.cards.values() if c.oracle_id == key
        )
    rounds = tuple(
        tuple(replace(pack, product=Product.COMMANDER_MASTERS) for pack in row)
        for row in host.rounds
    )
    draft = finish(prepare_draft(db, Profile.COMMANDER, SEATS, rounds, seed=9))

    def build(seat: str) -> CommanderBuild:
        choices = tuple(
            CommanderColorDeclaration(
                IdentitySnapshot.declare(record, f"commander:{seat}:{n}", c), c
            )
            for n, c in enumerate("UR", 1)
        )
        return CommanderBuild(
            seat,
            DeckDefinition(
                seat,
                [DeckEntry("Wastes", 58), DeckEntry(name, 2, board="commander")],
                [],
            ),
            (name, name),
            ("wastes",) * 58,
            choices,
        )

    builds = tuple(map(build, SEATS))
    data = None
    start = None
    if include_session_starter:
        from quorune.session import CommanderSession, SemanticRegistry

        data = draft.checkpoint_colors(db, builds, sealed_rounds=rounds)

        def start(blob: Any, *, builds_override: Any = None) -> Any:
            with patch(
                "quorune.session._compile_session_rules",
                return_value=SemanticRegistry(),
            ):
                return CommanderSession.create_private_commander_draft(
                    db,
                    draft,
                    builds if builds_override is None else builds_override,
                    sealed_rounds=rounds,
                    color_checkpoint=blob,
                )

    return SimpleNamespace(
        host=host,
        db=db,
        name=name,
        text=text,
        record=record,
        rounds=rounds,
        draft=draft,
        builds=builds,
        data=data,
        start=start,
    )


def find_priority_action_hint(
    case: Any,
    session: Any,
    engine: Any,
    source: Any,
    target: Any,
    *,
    seat: str = "A",
) -> tuple[dict[str, Any], str]:
    """Issue priority for ``seat``, assert cast targeting, checkpoint, and return ``(action, before_hash)``."""
    from quorune.record import authoritative_state_hash, checkpoint_envelope

    engine.state.priority_player = seat
    hints = engine._priority_action_hints(seat)
    action = next(
        row for row in hints["actions"] if row.get("card") == source.ref
    )
    case.assertEqual("cast", action["action"])
    case.assertIn(target.ref, action["target_schema"]["legal_refs"])
    case.assertFalse(
        {"A", "B", "C", "D"}.intersection(
            action["target_schema"]["legal_refs"]
        )
    )
    engine._issue_priority(seat, hints)
    session.initial_checkpoint = checkpoint_envelope(engine.state)
    session.commands.clear()
    session.decisions.clear()
    before = authoritative_state_hash(engine.state)
    return action, before


def advance_turn_to_next_player(engine: Any, next_player: str) -> str:
    """Advance ``engine.state`` to ``next_player``'s turn and roll turn history."""
    from quorune.turn_history import roll_turn_history

    prev = engine.state.active_player
    engine.state.turn_sequence += 1
    engine.state.active_player = next_player
    engine.state.priority_player = next_player
    engine.state.turn_history = roll_turn_history(
        engine.state.turn_history,
        next_turn_sequence=engine.state.turn_sequence,
        previous_active_player=prev,
    )
    return next_player


@contextmanager
def using_extended_registry(case: Any) -> Iterator[None]:
    """Temporarily swap ``case.registry`` and patch ``load_default_capability_registry`` to ``case.extended``."""
    saved = case.registry
    case.registry = case.extended
    try:
        with patch(
            "quorune.rules.capabilities.load_default_capability_registry",
            return_value=case.extended,
        ):
            yield
    finally:
        case.registry = saved


def run_afflict_blocked_and_unblocked(case: Any) -> None:
    """Execute the shared afflict blocked/unblocked combat trigger and replay check."""
    import scenario_protocol_fixture as scenario
    import test_fixed_keyword_event_effects as events
    from quorune.record import (
        authoritative_state_hash,
        checkpoint_envelope,
        replay_record,
    )

    cls = events.FixedKeywordEventEffectRuntimeTests
    cls.setUpClass()
    case.addCleanup(cls.tearDownClass)
    helper = cls()
    for block in (False, True):
        session = helper.session(2150506 + int(block), players=4)
        engine = session.engine
        source = helper.add_card(
            engine,
            seat="A",
            name="Afflict Event Fixture",
            ref="attacker",
            zone="battlefield",
        )
        program = helper.register(engine, source)
        blocker = engine.create_token(
            "C",
            name="Blocker",
            characteristics={
                "type_line": "Token Creature — Soldier",
                "power": "2",
                "toughness": "2",
            },
        )[0]
        source.attacking = "C"
        state = session.state
        state.active_player = "A"
        state.phase_index = 6
        state.phase, state.step = "combat", "declare_blockers"
        state.combat = events.CombatState(
            attackers_declared=True,
            had_attacking_creature=True,
            attackers={source.object_id: "C"},
            defending_players=["C"],
            attack_target_context={
                source.object_id: {
                    "target": "C",
                    "kind": "player",
                    "defending_player": "C",
                }
            },
        )
        before = {seat: state.players[seat].life for seat in "ABCD"}
        engine._begin_blocker_decisions()
        session.initial_checkpoint = checkpoint_envelope(state)
        session.commands.clear()
        session.decisions.clear()
        command = {"a": "block", "blk": {blocker: source.ref} if block else {}}
        result = scenario.accepted_action(case, session.act, "pilot:C", command)
        items = [item for item in state.stack if item.semantic_key == program.key]
        case.assertEqual(int(block), len(items))
        if block:
            case.assertEqual("C", items[0].context["defending_player"])
            for _ in range(16):
                if not state.stack:
                    break
                result = session.act(
                    session.pending_principals()[0], {"action_id": "pass"}
                )
                case.assertTrue(result.ok, result.summary)
            case.assertFalse(state.stack)
            before["C"] -= 2
        case.assertEqual(
            before, {seat: state.players[seat].life for seat in "ABCD"}
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "afflict"
            session.save(path)
            replay = replay_record(path, helper.db, verify=True)
        case.assertTrue(replay["ok"], replay)
        case.assertEqual(
            authoritative_state_hash(state), replay["final_state_hash"]
        )


def run_bare_vanishing(case: Any, vanish_module: Any) -> None:
    """Execute the shared bare vanishing lifecycle and replay check."""
    import scenario_protocol_fixture as scenario

    helper = case.fixture(vanish_module.VanishingRuntimeTests)
    session = helper.session(2150502)
    card = helper.add(session.engine, "Bare Clock", zone="hand")
    action = helper.ready(session, card, {"W": 1})
    helper.checkpoint(session)
    scenario.accepted_action(
        case, session.act, "pilot:A", {"action_id": action["id"], "pay": "auto"}
    )
    helper.resolve(session)
    case.assertEqual("battlefield", card.zone)
    case.assertEqual(0, card.counters.get("time", 0))
    helper.replay(session)
    helper.upkeep(session)
    case.assertFalse(session.state.stack)
    card.counters["time"] = 1
    helper.upkeep(session)
    helper.checkpoint(session)
    helper.resolve_top(session)
    case.assertEqual(0, card.counters.get("time", 0))
    case.assertEqual("battlefield", card.zone)
    case.assertTrue(helper.is_sacrifice(session.engine, session.state.stack[-1]))
    helper.resolve(session)
    case.assertEqual("graveyard", card.zone)
    helper.replay(session)
