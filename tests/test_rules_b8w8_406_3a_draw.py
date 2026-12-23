"""Rules B8-w8 live tests: CR 121.8 transaction deferred events & CR 406.3a face-down exile land play."""

from __future__ import annotations

import json
import unittest
from unittest import mock

from common import keep_all, load_assets, make_session
from quorune import CommanderEngine, CommanderSession, GameConfig
from quorune.drawing import (
    DrawEventRequest,
    RevealDrawnCardBySource,
    prepare_draw_event,
)
from quorune.drawing.miracle_model import (
    FixedMiracleCost,
    MIRACLE_TRIGGER_EVENT,
    MiracleDrawOpportunity,
)
from quorune.drawing.transaction import commit_prepared_draw_result
from quorune.errors import GameRuleError
from quorune.fixed_top_exile import ResolvingExileLandPlayIntent
from quorune.model import GameState, StackItem
from quorune.record import authoritative_state_hash
from quorune.rules.casting.commit import (
    PROCESS_DRAW_HOLD_ANNOTATION,
    active_process_draw_hold,
    commit_cast,
)
from quorune.rules.casting.model import CastProposalError, CastProposalRequest
from quorune.rules.casting.proposal import build_cast_proposal
from quorune.rules.land_play_permissions import (
    resolving_exile_land_play_options,
    resolving_exile_land_play_response,
    resolving_land_play_options,
)
from quorune.rules.library_selection import LibrarySelectionObjectIdentity
from quorune.zone_object_state import (
    _LIBRARY_EXILE_STAY,
    mark_library_card_exiled_face_down,
)
from native_database_fixture import native_database_teardown


def _make_duel(db, mishra, zimone, seed: int) -> CommanderSession:
    session = CommanderSession.create(
        db,
        {"A": zimone, "B": mishra},
        first_player="A",
        seed=seed,
        config=GameConfig(
            seed=seed,
            profile="commander_duel",
            auto_pass_empty_priority=False,
        ),
    )
    keep_all(session)
    session.engine.permissions.invalidate_current()
    session.engine.state.pending_decision = None
    return session


def _fund_mana_cost(pool: dict[str, int], mana_cost: str) -> None:
    tok = ""
    inside = False
    for ch in mana_cost:
        if ch == "{":
            inside = True
            tok = ""
        elif ch == "}":
            inside = False
            up = tok.upper()
            if up.isdigit():
                pool["C"] = pool.get("C", 0) + int(up)
            elif "/" in up:
                pool[up.split("/")[0]] = pool.get(up.split("/")[0], 0) + 1
            elif up in {"W", "U", "B", "R", "G", "C"}:
                pool[up] = pool.get(up, 0) + 1
        elif inside:
            tok += ch


def _simple_cast_proposal(engine, seat: str):
    state = engine.state
    state.active_player = seat
    state.phase = "precombat_main"
    state.step = "main"
    state.stack.clear()
    player = state.players[seat]
    chosen = None
    for oid in list(player.zones["hand"]) + list(player.zones["library"]):
        card = state.cards[oid]
        rec = engine.card_record(card)
        tline = (rec.type_line or "").casefold()
        if "land" in tline or "creature" not in tline:
            continue
        if rec.mana_cost and "{" in rec.mana_cost and "X" not in rec.mana_cost.upper():
            chosen = card
            break
    assert chosen is not None, "Expected a non-X creature card"
    if chosen.zone != "hand":
        engine._remove_from_zone(chosen)
        chosen.zone = "hand"
        player.zones["hand"].append(chosen.object_id)
    rec = engine.card_record(chosen)
    _fund_mana_cost(player.mana_pool, rec.mana_cost)
    proposal = build_cast_proposal(
        engine,
        CastProposalRequest(actor=seat, card_ref=chosen.ref, zones=("hand",)),
    )
    return chosen, proposal


def _move_land_to_exile(engine, seat: str):
    state = engine.state
    state.active_player = seat
    state.phase = "precombat_main"
    state.step = "main"
    state.stack.clear()
    player = state.players[seat]
    land = None
    for oid in list(player.zones["hand"]) + list(player.zones["library"]):
        card = state.cards[oid]
        rec = engine.card_record(card)
        if engine._land_play_faces(rec):
            land = card
            break
    assert land is not None, f"Expected a land card for seat {seat}"
    engine.move_card(land.object_id, "exile", log=False)
    return land


def _push_resolving_stack_item(engine, seat: str, stack_ref: str = "S-B8W8-1") -> StackItem:
    item = StackItem(
        stack_id=stack_ref,
        ref=stack_ref,
        kind="spell",
        controller=seat,
        label="B8w8 Test Exile Play",
        source_object_id="src-b8w8",
        context={"currently_resolving": True},
    )
    engine.state.stack.append(item)
    return item


def _make_battlefield_source(engine, seat: str):
    player = engine.state.players[seat]
    oid = player.zones["library"][0]
    card = engine.state.cards[oid]
    engine.move_card(card.object_id, "battlefield", controller=seat, log=False)
    card.phased_out = False
    return card


def _roundtrip_engine(db, engine: CommanderEngine) -> CommanderEngine:
    payload = json.loads(json.dumps(engine.state.to_dict()))
    restored_state = GameState.from_dict(payload)
    restored = CommanderEngine(db, restored_state, engine.semantics)
    restored.permissions.reissue_pending()
    return restored


class RulesB8W8Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_b8w8_121_8_live_commit_ordinary_draw_defers_source_reveal_and_miracle_events(self) -> None:
        session = _make_duel(self.db, self.mishra, self.zimone, seed=880101)
        engine = session.engine
        source = _make_battlefield_source(engine, "A")
        _spell, proposal = _simple_cast_proposal(engine, "A")
        top_card = engine.state.cards[engine.state.players["A"].zones["library"][-1]]
        miracle = MiracleDrawOpportunity.capture(
            top_card,
            event_id="draw:b8w8:miracle-complete",
            drawer="A",
            program_key="test:b8w8-miracle",
            cost=FixedMiracleCost.from_cost_text("{W}"),
            turn_sequence=engine.state.turn_sequence,
            turn_anchor=f"turn:{engine.state.turn_sequence}",
            library_size=len(engine.state.players["A"].zones["library"]),
            draw_ordinal=1,
        )
        src_action = RevealDrawnCardBySource(
            source_object_id=source.object_id,
            source_ref=source.ref,
            source_logical_object_id=source.logical_object_id,
            source_zone_change_counter=source.zone_change_counter,
        )

        dispatched: list[tuple[str, dict]] = []
        orig_dispatch = engine._dispatch_semantic_event
        orig_pay = engine._pay_for_cost
        mid_cast: dict[str, object] = {}

        def spy_dispatch(event, context, **kwargs):
            dispatched.append((event, dict(context)))
            return orig_dispatch(event, context, **kwargs)

        def spy_pay(*args, **kwargs):
            req = DrawEventRequest(
                event_id="draw:b8w8:live-deferred",
                player="A",
                reason="b8w8-live-deferred",
                library_size=len(engine.state.players["A"].zones["library"]),
                post_draw_actions=(src_action,),
            )
            prepared = prepare_draw_event(req, apnap_order=engine.apnap_order())
            commit_prepared_draw_result(engine, prepared, miracle=miracle)
            frame = active_process_draw_hold()
            mid_cast["queue_len"] = len(frame.deferred_events) if frame is not None else -1
            mid_cast["face_down"] = top_card.face_down
            mid_cast["revealed_to"] = list(top_card.revealed_to)
            mid_cast["dispatched_during_cast"] = [ev for ev, _ in dispatched]
            return orig_pay(*args, **kwargs)

        with (
            mock.patch(
                "quorune.drawing.miracle_discovery.discover_miracle_draw",
                return_value=miracle,
            ),
            mock.patch.object(engine, "_dispatch_semantic_event", side_effect=spy_dispatch),
            mock.patch.object(engine, "_pay_for_cost", side_effect=spy_pay),
        ):
            commit_cast(engine, proposal, {})

        miracle_event_name = MIRACLE_TRIGGER_EVENT.removesuffix(".self")
        self.assertEqual(2, mid_cast["queue_len"])
        self.assertTrue(mid_cast["face_down"])
        self.assertEqual([], mid_cast["revealed_to"])
        self.assertNotIn("card.draw.revealed_by_source", mid_cast["dispatched_during_cast"])
        self.assertNotIn(miracle_event_name, mid_cast["dispatched_during_cast"])

        deferred_after = [
            (ev, ctx)
            for ev, ctx in dispatched
            if ev in {"card.draw.revealed_by_source", miracle_event_name}
        ]
        self.assertEqual(
            ["card.draw.revealed_by_source", miracle_event_name],
            [ev for ev, _ in deferred_after],
        )
        src_ctx = deferred_after[0][1]
        self.assertEqual("A", src_ctx["player"])
        self.assertEqual(top_card.ref, src_ctx["object"])
        self.assertEqual(source.ref, src_ctx["source"])
        self.assertEqual(source.object_id, src_ctx["reveal_source_object_id"])
        self.assertEqual(source.logical_object_id, src_ctx["reveal_source_logical_object_id"])
        self.assertEqual("b8w8-live-deferred", src_ctx["reason"])

        mir_ctx = deferred_after[1][1]
        self.assertEqual(top_card.ref, mir_ctx["card"])
        self.assertEqual("A", mir_ctx["player"])
        self.assertEqual(miracle.to_dict(), mir_ctx["miracle_opportunity"])

        self.assertFalse(top_card.face_down)
        self.assertNotIn(PROCESS_DRAW_HOLD_ANNOTATION, top_card.annotations)
        self.assertEqual(["A", "B"], top_card.revealed_to)

    def test_b8w8_121_8_live_commit_ordinary_draw_suppresses_deferred_events_on_cast_reversal(self) -> None:
        session = _make_duel(self.db, self.mishra, self.zimone, seed=880102)
        engine = session.engine
        source = _make_battlefield_source(engine, "A")
        _spell, proposal = _simple_cast_proposal(engine, "A")
        top_card = engine.state.cards[engine.state.players["A"].zones["library"][-1]]
        miracle = MiracleDrawOpportunity.capture(
            top_card,
            event_id="draw:b8w8:miracle-reverse",
            drawer="A",
            program_key="test:b8w8-miracle-rev",
            cost=FixedMiracleCost.from_cost_text("{W}"),
            turn_sequence=engine.state.turn_sequence,
            turn_anchor=f"turn:{engine.state.turn_sequence}",
            library_size=len(engine.state.players["A"].zones["library"]),
            draw_ordinal=1,
        )
        src_action = RevealDrawnCardBySource(
            source_object_id=source.object_id,
            source_ref=source.ref,
            source_logical_object_id=source.logical_object_id,
            source_zone_change_counter=source.zone_change_counter,
        )

        dispatched: list[str] = []
        orig_dispatch = engine._dispatch_semantic_event

        def spy_dispatch(event, context, **kwargs):
            dispatched.append(event)
            return orig_dispatch(event, context, **kwargs)

        def fail_pay(*_args, **_kwargs):
            req = DrawEventRequest(
                event_id="draw:b8w8:live-reversed",
                player="A",
                reason="b8w8-live-reversed",
                library_size=len(engine.state.players["A"].zones["library"]),
                post_draw_actions=(src_action,),
            )
            prepared = prepare_draw_event(req, apnap_order=engine.apnap_order())
            commit_prepared_draw_result(engine, prepared, miracle=miracle)
            frame = active_process_draw_hold()
            self.assertIsNotNone(frame)
            self.assertEqual(2, len(frame.deferred_events))
            raise CastProposalError("Simulated reversal", reason="mana_unpayable")

        with (
            mock.patch(
                "quorune.drawing.miracle_discovery.discover_miracle_draw",
                return_value=miracle,
            ),
            mock.patch.object(engine, "_dispatch_semantic_event", side_effect=spy_dispatch),
            mock.patch.object(engine, "_pay_for_cost", side_effect=fail_pay),
        ):
            with self.assertRaises(CastProposalError):
                commit_cast(engine, proposal, {})

        miracle_event_name = MIRACLE_TRIGGER_EVENT.removesuffix(".self")
        self.assertIsNone(active_process_draw_hold())
        self.assertFalse(top_card.face_down)
        self.assertNotIn(PROCESS_DRAW_HOLD_ANNOTATION, top_card.annotations)
        self.assertEqual([], top_card.revealed_to)
        self.assertNotIn("card.draw.revealed_by_source", dispatched)
        self.assertNotIn(miracle_event_name, dispatched)

    def test_b8w8_406_3a_non_hideaway_face_down_exile_land_play_reveals_before_entry_and_replays(self) -> None:
        session = _make_duel(self.db, self.mishra, self.zimone, seed=880201)
        engine = session.engine
        land = _move_land_to_exile(engine, "A")
        mark_library_card_exiled_face_down(land, viewer="A")
        item = _push_resolving_stack_item(engine, "A")

        # Default non-Hideaway caller must still refuse face-down exile cards.
        self.assertEqual((), resolving_exile_land_play_options(engine, "A", land))

        # Explicit CR 406.3a authorization allows authorized viewer to see options.
        options = resolving_exile_land_play_options(
            engine, "A", land, authorized_face_down=True
        )
        self.assertTrue(options)
        chosen = options[0]
        self.assertEqual("land", chosen["kind"])
        self.assertEqual(land.ref, chosen["card"])

        identity = LibrarySelectionObjectIdentity(
            land.object_id, land.logical_object_id, land.ref
        )
        intent = ResolvingExileLandPlayIntent(
            actor="A",
            stack_ref=item.ref,
            card=identity,
            option_id=chosen["id"],
        )

        # Verify response reveals face up in exile before entering battlefield.
        replay_engine = _roundtrip_engine(self.db, engine)
        resp = resolving_exile_land_play_response(engine, "A", intent)
        self.assertEqual("exile", resp["from"])
        self.assertEqual("exile", land.zone)
        self.assertFalse(land.face_down)
        self.assertNotIn(_LIBRARY_EXILE_STAY, land.annotations)
        self.assertEqual(["A", "B"], land.known_to)
        self.assertEqual(["A", "B"], land.revealed_to)

        # Full _play_land path turns the land face up before move_card and replays identically.
        observed: dict[str, object] = {}
        orig_move = replay_engine.move_card

        def spy_move(object_id, destination, *args, **kwargs):
            if object_id == land.object_id and destination == "battlefield":
                c = replay_engine.state.cards[object_id]
                observed["zone"] = c.zone
                observed["face_down"] = c.face_down
                observed["revealed_to"] = list(c.revealed_to)
            return orig_move(object_id, destination, *args, **kwargs)

        replay_engine_2 = _roundtrip_engine(self.db, replay_engine)
        with mock.patch.object(replay_engine, "move_card", side_effect=spy_move):
            replay_engine._play_land("A", {}, resolving=intent)
        replay_engine_2._play_land("A", {}, resolving=intent)

        self.assertEqual("exile", observed["zone"])
        self.assertFalse(observed["face_down"])
        self.assertEqual(["A", "B"], observed["revealed_to"])
        self.assertEqual("battlefield", replay_engine.state.cards[land.object_id].zone)
        self.assertFalse(replay_engine.state.cards[land.object_id].face_down)
        self.assertEqual(
            authoritative_state_hash(replay_engine.state),
            authoritative_state_hash(replay_engine_2.state),
        )

    def test_b8w8_406_3a_face_down_exile_land_play_guards_privacy_ownership_timing_and_zone(self) -> None:
        session = make_session(
            self.db, self.mishra, self.zimone, players=4, seed=880202, auto_pass_empty=False
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None

        land = _move_land_to_exile(engine, "A")
        mark_library_card_exiled_face_down(land, viewer="A")
        item_a = _push_resolving_stack_item(engine, "A", stack_ref="S-A")
        item_b = _push_resolving_stack_item(engine, "B", stack_ref="S-B")

        # 1) Multiplayer projection hides face-down land from B, C, D.
        for opp in ("B", "C", "D"):
            pkt = session.packet(f"pilot:{opp}", full=True)
            self.assertNotIn(land.printed_name, json.dumps(pkt))
            opp_exile = pkt["state"]["players"]["A"]["ex"]
            entry = next((row for row in opp_exile if row.get("id") == land.ref), None)
            self.assertEqual({"id": land.ref, "n": "?", "fd": 1}, entry)

        # 2) Unauthorized viewer must return () without probing card_record.
        with mock.patch.object(
            engine,
            "card_record",
            side_effect=AssertionError("unauthorized viewer must not read card_record"),
        ):
            self.assertEqual(
                (),
                resolving_exile_land_play_options(
                    engine, "B", land, authorized_face_down=True
                ),
            )

        # 3) Wrong owner fails closed even if viewer has look permission.
        options_a = resolving_exile_land_play_options(
            engine, "A", land, authorized_face_down=True
        )
        self.assertTrue(options_a)
        foreign_land = _move_land_to_exile(engine, "B")
        mark_library_card_exiled_face_down(foreign_land, viewer="B")
        with mock.patch(
            "quorune.zone_object_state.face_down_exile_viewers",
            return_value=frozenset({"A"}),
        ):
            self.assertEqual(
                (),
                resolving_exile_land_play_options(
                    engine, "A", foreign_land, authorized_face_down=True
                ),
            )
            foreign_id = LibrarySelectionObjectIdentity(
                foreign_land.object_id, foreign_land.logical_object_id, foreign_land.ref
            )
            with self.assertRaises(GameRuleError):
                resolving_exile_land_play_response(
                    engine,
                    "A",
                    ResolvingExileLandPlayIntent(
                        actor="A",
                        stack_ref=item_a.ref,
                        card=foreign_id,
                        option_id=options_a[0]["id"],
                    ),
                )
        self.assertTrue(foreign_land.face_down)
        self.assertEqual([], foreign_land.revealed_to)

        # 4) Wrong turn / no land play quota fails closed without revealing.
        engine.state.active_player = "B"
        self.assertEqual(
            (),
            resolving_exile_land_play_options(
                engine, "A", land, authorized_face_down=True
            ),
        )
        land_id = LibrarySelectionObjectIdentity(
            land.object_id, land.logical_object_id, land.ref
        )
        with self.assertRaises(GameRuleError):
            resolving_exile_land_play_response(
                engine,
                "A",
                ResolvingExileLandPlayIntent(
                    actor="A",
                    stack_ref=item_a.ref,
                    card=land_id,
                    option_id=options_a[0]["id"],
                ),
            )
        self.assertTrue(land.face_down)
        engine.state.active_player = "A"

        # 5) Wrong stack controller fails closed without revealing.
        with self.assertRaises(GameRuleError):
            resolving_exile_land_play_response(
                engine,
                "B",
                ResolvingExileLandPlayIntent(
                    actor="B",
                    stack_ref=item_b.ref,
                    card=land_id,
                    option_id=options_a[0]["id"],
                ),
            )
        self.assertTrue(land.face_down)

        # 6) Non-exile origins never accept face-down land play.
        for bad_origin in ("library", "graveyard"):
            with self.subTest(origin=bad_origin):
                self.assertEqual(
                    (),
                    resolving_land_play_options(
                        engine,
                        "A",
                        land,
                        origin=bad_origin,
                        authorized_face_down=True,
                    ),
                )

        # 7) Unviewed face-down exile card (no stay) fails closed without probing card_record.
        unviewed = _move_land_to_exile(engine, "A")
        unviewed.face_down = True
        unviewed.known_to = []
        unviewed.revealed_to = []
        with mock.patch.object(
            engine,
            "card_record",
            side_effect=AssertionError("unviewed face-down card must not read card_record"),
        ):
            self.assertEqual(
                (),
                resolving_exile_land_play_options(
                    engine, "A", unviewed, authorized_face_down=True
                ),
            )

        # 8) Stale incarnation fails closed without revealing.
        land.zone_change_counter += 1
        with self.assertRaises(GameRuleError):
            resolving_exile_land_play_response(
                engine,
                "A",
                ResolvingExileLandPlayIntent(
                    actor="A",
                    stack_ref=item_a.ref,
                    card=land_id,
                    option_id=options_a[0]["id"],
                ),
            )
        self.assertTrue(land.face_down)


if __name__ == "__main__":
    unittest.main()
