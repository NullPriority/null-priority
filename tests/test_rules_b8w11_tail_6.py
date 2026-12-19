"""Focused B8-w11 tests for CR 406.3a, 121.2d, 400.6, and 122.6a."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from common import ROOT, keep_all, load_assets, make_session
from quorune import CommanderEngine, CommanderSession, GameConfig
from quorune.carddb import CardDatabase
from quorune.decision_completion import dispatch_completed_decision
from quorune.deck import DeckDefinition, DeckEntry
from quorune.drawing import DrawError, QueuedDraw, begin_draw_batch
from quorune.drawing.coordinator import order_turn_draws
from quorune.errors import GameRuleError
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.record import authoritative_state_hash
from quorune.replacement.application import _create_affected_object_counter_event
from quorune.replacement.model import AffectedObject, ReplaceableEvent
from quorune.replacement.operations import CreateAffectedObjectCounter
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.self_entry_counters import (
    SELF_ENTRY_COUNTER_HANDLER_ID,
    SelfEntryCounterHandler,
)
from quorune.semantic_runtime.zone_replacement_inputs import (
    source_local_zone_replacement_effects,
)
from quorune.semantic_runtime.zone_replacement_model import ZoneChangeSubjectSnapshot
from quorune.semantic_runtime.zone_replacements import (
    default_zone_change_replacement_registry,
)
from quorune.semantics import SemanticProgram
from quorune.zone_object_state import mark_library_card_exiled_face_down
from quorune.zone_trigger_events import ZoneTransitionKind
from scripts.build_test_database import build_fixture_database


def _roundtrip_engine(db: CardDatabase, engine: CommanderEngine) -> CommanderEngine:
    from quorune.model import GameState

    restored = GameState.from_dict(engine.state.to_dict())
    rebuilt = CommanderEngine(db, restored)
    rebuilt.semantics = engine.semantics
    return rebuilt


def _make_thg_session(db: CardDatabase, deck: DeckDefinition, seed: int) -> CommanderSession:
    config = GameConfig(
        seed=seed,
        profile="commander_multiplayer",
        auto_pass_empty_priority=False,
        auto_draw=False,
    )
    session = CommanderSession.create(
        db,
        {"A": deck, "B": deck, "C": deck, "D": deck},
        first_player="A",
        seed=seed,
        config=config,
    )
    from dataclasses import replace

    session.engine.state.config = replace(
        session.engine.state.config,
        format_name="two_headed_giant",
        giant_teams={"A": "team1", "C": "team1", "B": "team2", "D": "team2"},
        giant_order=(("A", "C"), ("B", "D")),
    )
    session.engine.state.turn_order = ["A", "B", "C", "D"]
    session.engine.state.active_player = "A"
    session.engine.permissions.invalidate_current()
    session.engine.state.pending_decision = None
    return session


def _move_land_to_exile(engine: CommanderEngine, seat: str) -> CardInstance:
    state = engine.state
    state.active_player = seat
    state.phase = "precombat_main"
    state.step = "main"
    state.stack.clear()
    player = state.players[seat]
    for oid in list(player.zones["hand"]) + list(player.zones["library"]):
        card = state.cards[oid]
        rec = engine.card_record(card)
        if engine._land_play_faces(rec):
            engine.move_card(card.object_id, "exile", log=False)
            return card
    raise AssertionError(f"Expected a land card for seat {seat}")


class RulesB8w11Tail6Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db, cls.mishra, cls.zimone = load_assets()
        fixture_db = Path(cls.tmp.name) / "b8w11_tail_6.sqlite3"
        build_fixture_database(
            [
                ROOT / "tests/fixtures/self-graveyard-reveal-and-owner-shuffle-cards.json",
                ROOT / "tests/fixtures/devour-entry-counted-results-cards.json",
            ],
            fixture_db,
        )
        cls.fixture_db = CardDatabase(fixture_db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "B8w11",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Darksteel Colossus", 1),
                DeckEntry("Plains", 40),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.fixture_db.close()
        cls.tmp.cleanup()

    def test_b8w11_406_3a_direct_play_land_reveals_face_down_exile_before_move_and_replays(self) -> None:
        session = make_session(
            self.db, self.mishra, self.zimone, players=2, seed=81101, auto_pass_empty=False
        )
        keep_all(session)
        e1 = session.engine
        e1.permissions.invalidate_current()
        e1.state.pending_decision = None
        land1 = _move_land_to_exile(e1, "A")
        mark_library_card_exiled_face_down(land1, viewer="A")
        e2 = _roundtrip_engine(self.db, e1)
        land2 = e2.state.cards[land1.object_id]
        observed: dict[str, object] = {}
        orig_move = e1.move_card

        def spy_move(object_id, destination, *args, **kwargs):
            if object_id == land1.object_id and destination == "battlefield":
                c = e1.state.cards[object_id]
                observed["zone"] = c.zone
                observed["face_down"] = c.face_down
                observed["revealed_to"] = list(c.revealed_to)
            return orig_move(object_id, destination, *args, **kwargs)

        with (
            mock.patch(
                "quorune.rules.source_land_plays.source_land_play_choices",
                return_value=("base",),
            ),
            mock.patch.object(e1, "_compiled_land_play_permission", return_value=True),
            mock.patch.object(e1, "move_card", side_effect=spy_move),
        ):
            e1._play_land("A", {"card": land1.ref, "from": "exile"})
        with (
            mock.patch(
                "quorune.rules.source_land_plays.source_land_play_choices",
                return_value=("base",),
            ),
            mock.patch.object(e2, "_compiled_land_play_permission", return_value=True),
        ):
            e2._play_land("A", {"card": land2.ref, "from": "exile"})

        self.assertEqual("exile", observed["zone"])
        self.assertFalse(observed["face_down"])
        self.assertEqual(["A", "B"], observed["revealed_to"])
        self.assertEqual("battlefield", e1.state.cards[land1.object_id].zone)
        self.assertFalse(e1.state.cards[land1.object_id].face_down)
        self.assertEqual(authoritative_state_hash(e1.state), authoritative_state_hash(e2.state))

    def test_b8w11_406_3a_direct_play_land_unauthorized_and_multiplayer_privacy(self) -> None:
        session = make_session(
            self.db, self.mishra, self.zimone, players=4, seed=81102, auto_pass_empty=False
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        land = _move_land_to_exile(engine, "A")
        mark_library_card_exiled_face_down(land, viewer="A")

        # Multiplayer projection hides face-down card identity from every opponent.
        for opp in ("B", "C", "D"):
            pkt = session.packet(f"pilot:{opp}", full=True)
            self.assertNotIn(land.printed_name, json.dumps(pkt))
            entry = next(row for row in pkt["state"]["players"]["A"]["ex"] if row.get("id") == land.ref)
            self.assertEqual({"id": land.ref, "n": "?", "fd": 1}, entry)

        # Unauthorized direct _play_land fails closed before reveal.
        with self.assertRaises(GameRuleError):
            engine._play_land("A", {"card": land.ref, "from": "exile"})
        self.assertTrue(land.face_down)
        self.assertEqual("exile", land.zone)
        self.assertEqual([], land.revealed_to)

        # Opponent cannot play A's face-down exile card either.
        engine.state.active_player = "B"
        with self.assertRaises(GameRuleError):
            engine._play_land("B", {"card": land.ref, "from": "exile"})
        self.assertTrue(land.face_down)
        self.assertEqual([], land.revealed_to)

    def _run_thg_draw_batch(self, seed: int, team1_order: list[str], team2_order: list[str]):
        session = _make_thg_session(self.fixture_db, self.deck, seed=seed)
        engine = session.engine
        # Interleaved seats: turn_order = [A, B, C, D], teams = (A, C) and (B, D).
        draws = (
            QueuedDraw("A", 1, "b8w11 wheel"),
            QueuedDraw("B", 1, "b8w11 wheel"),
            QueuedDraw("C", 1, "b8w11 wheel"),
            QueuedDraw("D", 1, "b8w11 wheel"),
        )
        from quorune.drawing.transaction import commit_prepared_draw_result as real_commit

        draw_log: list[str] = []

        def spy_commit(host, prepared, *args, **kwargs):
            draw_log.append(prepared.request.player)
            return real_commit(host, prepared, *args, **kwargs)

        with mock.patch("quorune.drawing.coordinator.commit_prepared_draw_result", side_effect=spy_commit):
            begin_draw_batch(engine, draws)
            dec1 = engine.state.pending_decision
            self.assertIsNotNone(dec1)
            self.assertEqual("draw.team_order", dec1.kind)
            self.assertEqual(["A"], dec1.actors)
            self.assertEqual(["A", "C"], dec1.payload_by_actor["A"]["players"])
            self.assertEqual([], draw_log)

            dec1.responses = {"A": {"action": "order", "order": team1_order}}
            engine.state.pending_decision = None
            dispatch_completed_decision(engine, dec1)

            dec2 = engine.state.pending_decision
            self.assertIsNotNone(dec2)
            self.assertEqual("draw.team_order", dec2.kind)
            self.assertEqual(["B"], dec2.actors)
            self.assertEqual(["B", "D"], dec2.payload_by_actor["B"]["players"])
            self.assertEqual([], draw_log)

            dec2.responses = {"B": {"action": "order", "order": team2_order}}
            engine.state.pending_decision = None
            dispatch_completed_decision(engine, dec2)

        return engine, draw_log

    def test_b8w11_121_2d_two_headed_giant_effect_draw_groups_and_prompts_each_team_with_replay(self) -> None:
        e1, log1 = self._run_thg_draw_batch(81103, ["C", "A"], ["D", "B"])
        session_replay = _make_thg_session(self.fixture_db, self.deck, seed=81103)
        session_replay.engine.state.game_id = e1.state.game_id
        # Compare draw logs and hand sizes deterministically on the same game_id replay.
        draws = (
            QueuedDraw("A", 1, "b8w11 wheel"),
            QueuedDraw("B", 1, "b8w11 wheel"),
            QueuedDraw("C", 1, "b8w11 wheel"),
            QueuedDraw("D", 1, "b8w11 wheel"),
        )
        e2 = _roundtrip_engine(self.fixture_db, session_replay.engine)
        begin_draw_batch(e2, draws)
        d1 = e2.state.pending_decision
        d1.responses = {"A": {"action": "order", "order": ["C", "A"]}}
        e2.state.pending_decision = None
        dispatch_completed_decision(e2, d1)
        d2 = e2.state.pending_decision
        d2.responses = {"B": {"action": "order", "order": ["D", "B"]}}
        e2.state.pending_decision = None
        dispatch_completed_decision(e2, d2)
        self.assertEqual(["C", "A", "D", "B"], log1)
        self.assertEqual(
            {s: len(e1.state.players[s].zones["hand"]) for s in "ABCD"},
            {s: len(e2.state.players[s].zones["hand"]) for s in "ABCD"},
        )
        # Ensure exact replay equality with cloned initial engine state.
        e3 = _roundtrip_engine(self.fixture_db, session_replay.engine)
        begin_draw_batch(e3, draws)
        d3_1 = e3.state.pending_decision
        d3_1.responses = {"A": {"action": "order", "order": ["C", "A"]}}
        e3.state.pending_decision = None
        dispatch_completed_decision(e3, d3_1)
        d3_2 = e3.state.pending_decision
        d3_2.responses = {"B": {"action": "order", "order": ["D", "B"]}}
        e3.state.pending_decision = None
        dispatch_completed_decision(e3, d3_2)
        self.assertEqual(authoritative_state_hash(e2.state), authoritative_state_hash(e3.state))

    def test_b8w11_121_2d_two_headed_giant_invalid_team_order_and_wrong_actor_fail_closed(self) -> None:
        session = _make_thg_session(self.fixture_db, self.deck, seed=81104)
        engine = session.engine
        draws = (
            QueuedDraw("A", 1, "b8w11 wheel"),
            QueuedDraw("B", 1, "b8w11 wheel"),
            QueuedDraw("C", 1, "b8w11 wheel"),
            QueuedDraw("D", 1, "b8w11 wheel"),
        )
        # Direct order_turn_draws rejects cross-team ordering.
        with self.assertRaises(DrawError):
            order_turn_draws(engine, draws, ("A", "B", "C", "D"))

        begin_draw_batch(engine, draws)
        dec = engine.state.pending_decision
        self.assertIsNotNone(dec)
        self.assertEqual("draw.team_order", dec.kind)

        # Wrong seat (cross-team) rejected.
        bad_cross = deepcopy(dec)
        bad_cross.responses = {"A": {"action": "order", "order": ["A", "B"]}}
        with self.assertRaises(GameRuleError):
            dispatch_completed_decision(engine, bad_cross)

        # Duplicate / missing seat rejected.
        bad_dup = deepcopy(dec)
        bad_dup.responses = {"A": {"action": "order", "order": ["A", "A"]}}
        with self.assertRaises(GameRuleError):
            dispatch_completed_decision(engine, bad_dup)

        # Wrong actor rejected.
        bad_actor = deepcopy(dec)
        bad_actor.actors = ["C"]
        bad_actor.responses = {"C": {"action": "order", "order": ["C", "A"]}}
        with self.assertRaises(GameRuleError):
            dispatch_completed_decision(engine, bad_actor)

    def test_b8w11_121_2d_two_headed_giant_single_per_team_skips_prompt_and_groups_active_first(self) -> None:
        session = _make_thg_session(self.fixture_db, self.deck, seed=81105)
        engine = session.engine
        # Only one seat per team draws, out of team order (nonactive B listed first).
        draws = (
            QueuedDraw("D", 1, "b8w11 pair"),
            QueuedDraw("C", 1, "b8w11 pair"),
        )
        from quorune.drawing.transaction import commit_prepared_draw_result as real_commit

        draw_log: list[str] = []

        def spy_commit(host, prepared, *args, **kwargs):
            draw_log.append(prepared.request.player)
            return real_commit(host, prepared, *args, **kwargs)

        with mock.patch("quorune.drawing.coordinator.commit_prepared_draw_result", side_effect=spy_commit):
            begin_draw_batch(engine, draws)

        self.assertIsNone(engine.state.pending_decision)
        # Active team member C must draw before nonactive team member D.
        self.assertEqual(["C", "D"], draw_log)

    def test_b8w11_400_6_source_local_passes_prospective_battlefield_zone_and_controller(self) -> None:
        session = make_session(
            self.fixture_db, self.deck, self.deck, players=2, seed=81106, auto_pass_empty=False
        )
        keep_all(session)
        engine = session.engine
        record = self.fixture_db.lookup("Darksteel Colossus", fuzzy=False)
        ir = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        register_generated_programs(
            self.fixture_db,
            engine.semantics,
            [record],
            capability_registry=self.registry,
            capability_profile="commander_review",
            compiled_oracle_irs={record.oracle_id: (record, ir)},
        )
        card = next(
            c for c in engine.state.cards.values()
            if c.owner == "A" and c.printed_name == "Darksteel Colossus"
        )
        program = SemanticProgram(
            key="synthetic:b8w11:bf-check",
            label="Synthetic check",
            oracle_id=record.oracle_id,
            ability_id="static:b8w11",
            active_zone="all",
            event="zone.change",
            effects=[],
            handlers=(),
            provenance={"authored_by": "test-b8w11"},
        )
        calls: list[dict[str, object]] = []

        def spy_applicable(host, prog, c, *, prospective_zone=None, prospective_controller=None):
            calls.append(
                {
                    "prospective_zone": prospective_zone,
                    "prospective_controller": prospective_controller,
                }
            )
            return True

        registry = default_zone_change_replacement_registry()
        bf_subject = ZoneChangeSubjectSnapshot(
            object_id=card.object_id,
            object_ref=card.ref,
            logical_object_id=card.logical_object_id,
            owner="A",
            controller="A",
            origin="library",
            destination="battlefield",
            destination_controller="B",
            entry_face_id="front",
            object_types=("artifact", "creature"),
            is_card_object=True,
        )
        gy_subject = ZoneChangeSubjectSnapshot(
            object_id=card.object_id,
            object_ref=card.ref,
            logical_object_id=card.logical_object_id,
            owner="A",
            controller="A",
            origin="library",
            destination="graveyard",
            destination_controller="A",
            entry_face_id="front",
            object_types=("artifact", "creature"),
            is_card_object=True,
        )
        with mock.patch(
            "quorune.semantic_runtime.self_entry_counters.program_static_component_is_applicable",
            side_effect=spy_applicable,
        ):
            source_local_zone_replacement_effects(engine, registry, record, card, bf_subject, (program,))
            source_local_zone_replacement_effects(engine, registry, record, card, gy_subject, (program,))
            fd_card = deepcopy(card)
            fd_card.face_down = True
            own_fd_bf = ZoneChangeSubjectSnapshot(
                object_id=fd_card.object_id,
                object_ref=fd_card.ref,
                logical_object_id=fd_card.logical_object_id,
                owner="A",
                controller="A",
                origin="library",
                destination="battlefield",
                destination_controller="A",
                entry_face_id="front",
                object_types=("artifact", "creature"),
                is_card_object=True,
            )
            source_local_zone_replacement_effects(engine, registry, record, fd_card, own_fd_bf, (program,))

        self.assertEqual(
            [
                {"prospective_zone": "battlefield", "prospective_controller": "B"},
                {"prospective_zone": None, "prospective_controller": None},
                {"prospective_zone": None, "prospective_controller": None},
            ],
            calls,
        )

    def test_b8w11_122_6a_entering_permanent_defaults_placing_player_to_destination_controller(self) -> None:
        subject = ZoneChangeSubjectSnapshot(
            object_id="obj-1",
            object_ref="C1",
            logical_object_id="log-1",
            owner="A",
            controller="A",
            origin="graveyard",
            destination="battlefield",
            destination_controller="B",
            entry_face_id="front",
            object_types=("creature",),
            is_card_object=True,
        )
        handler = SelfEntryCounterHandler()
        effect = handler.subject_replacement_effect(
            {
                "handler_id": SELF_ENTRY_COUNTER_HANDLER_ID,
                "schema_version": 1,
                "event": "zone.change",
                "counter_name": "+1/+1",
                "amount": 2,
                "optional": False,
                "rule_id": "122.6a",
            },
            subject=subject,
            component_id="comp-1",
        )
        op = effect.operations[0]
        self.assertIsInstance(op, CreateAffectedObjectCounter)
        self.assertEqual("B", op.placing_player)

        event = ReplaceableEvent(
            event_id="evt-1",
            kind="zone.change",
            affected_player=None,
            affected_object=AffectedObject(object_id="obj-1", owner="A", controller="A"),
            payload={
                "object_ref": "C1",
                "destination": "battlefield",
                "destination_controller": "B",
                "object_types": ["creature"],
            },
        )
        children: list[ReplaceableEvent] = []
        _create_affected_object_counter_event(event, event.payload, children, op, effect_id=effect.effect_id)
        self.assertEqual(1, len(children))
        self.assertEqual("B", children[0].payload["placing_player"])
        self.assertEqual("B", children[0].affected_object.controller)

    def test_b8w11_122_6a_explicit_placing_player_override_preserves_specified_player(self) -> None:
        op = CreateAffectedObjectCounter(
            counter_name="+1/+1",
            amount=3,
            placing_player="C",
            source_ref="C1",
            sequence=0,
        )
        event = ReplaceableEvent(
            event_id="evt-2",
            kind="zone.change",
            affected_player=None,
            affected_object=AffectedObject(object_id="obj-1", owner="A", controller="A"),
            payload={
                "object_ref": "C1",
                "destination": "battlefield",
                "destination_controller": "B",
                "object_types": ["creature"],
            },
        )
        children: list[ReplaceableEvent] = []
        _create_affected_object_counter_event(event, event.payload, children, op, effect_id="eff-explicit")
        self.assertEqual(1, len(children))
        self.assertEqual("C", children[0].payload["placing_player"])
        self.assertEqual("B", children[0].affected_object.controller)


if __name__ == "__main__":
    unittest.main()
