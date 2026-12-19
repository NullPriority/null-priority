from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from common import ROOT, keep_all, load_fixture_decks, make_session
from quorune.carddb import CardDatabase
from quorune.errors import GameRuleError
from quorune.fractional_quantity_model import HalfQuantitySpec
from quorune.milling import (
    MillRequest,
    commit_mill,
    mill_cards,
    mill_player_batch,
    mill_request,
    prepare_mill,
)
from quorune.model import CardInstance
from quorune.projection import StateProjector
from quorune.query_effect_amount_model import OpponentHandMillCount
from quorune.record import authoritative_state_hash
from quorune.rules.damage_snapshots import source_snapshot
from quorune.rules.graveyard_arrival_order import GraveyardArrivalChoiceRequired
from quorune.selected_graveyard_mill_count import SelectedGraveyardMillCount
from scripts.build_test_database import build_fixture_database


def _build_db(directory: str) -> CardDatabase:
    database = Path(directory) / "b9w7-mill.sqlite3"
    build_fixture_database(
        [
            ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
            ROOT / "tests" / "fixtures" / "mill-cards.json",
        ],
        database,
    )
    return CardDatabase(database)


class RulesB9W7Mill70117aAndAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = _build_db(cls.temporary.name)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.temporary.cleanup()

    def session(self, seed: int, *, players: int = 4):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.pending_trigger_batches.clear()
        engine.state.stack.clear()
        engine.state.priority_player = None
        engine.state.priority_passes = []
        session.commands.clear()
        session.decisions.clear()
        return session

    @staticmethod
    def isolate_library(engine, seat: str, count: int) -> tuple[CardInstance, ...]:
        library = engine.state.players[seat].zones["library"]
        keep = set(library[-count:])
        for object_id in list(library):
            if object_id not in keep:
                engine.move_card(object_id, "outside", log=False)
        return tuple(
            engine.state.cards[object_id]
            for object_id in reversed(engine.state.players[seat].zones["library"])
        )

    def test_701_17a_repeated_mill_and_dynamic_counts(self) -> None:
        session = self.session(70117701)
        engine = session.engine
        top = self.isolate_library(engine, "B", 5)

        # Repeated sequential mills advance from the shrinking top of the library.
        first = mill_cards(engine, MillRequest("A", "B", 2, "repeat-1"))
        second = mill_cards(engine, MillRequest("A", "B", 2, "repeat-2"))
        self.assertEqual((top[0].ref, top[1].ref), first.refs)
        self.assertEqual((top[2].ref, top[3].ref), second.refs)
        self.assertEqual(1, len(engine.state.players["B"].zones["library"]))

        # Dynamic count: half library rounded up/down on remaining card.
        req_up = mill_request(engine, actor="A", player="B", count=HalfQuantitySpec("up"), reason="half-up")
        self.assertEqual(1, req_up.count)
        req_down = mill_request(engine, actor="A", player="B", count=HalfQuantitySpec("down"), reason="half-down")
        self.assertEqual(0, req_down.count)

        # Dynamic count: opponent hand size fails closed for controller self-mill.
        with self.assertRaisesRegex(GameRuleError, "cannot apply to its controller"):
            mill_request(engine, actor="A", player="A", count=OpponentHandMillCount(), reason="self-hand")
        hand_count = len(engine.state.players["C"].zones["hand"])
        req_hand = mill_request(engine, actor="A", player="C", count=OpponentHandMillCount(), reason="opp-hand")
        self.assertEqual(hand_count, req_hand.count)

        # Dynamic count: selected graveyard counts only card objects.
        req_gy = mill_request(engine, actor="A", player="B", count=SelectedGraveyardMillCount(), reason="gy-size")
        self.assertEqual(4, req_gy.count)

        # Finishing the final card with an oversized request truncates cleanly.
        third = mill_cards(engine, req_gy)
        self.assertEqual((top[4].ref,), third.refs)
        self.assertEqual(0, len(engine.state.players["B"].zones["library"]))

    def test_701_17a_each_player_batch_is_simultaneous_and_privacy_safe(self) -> None:
        session = self.session(70117702)
        engine = session.engine
        top_b = self.isolate_library(engine, "B", 2)
        top_c = self.isolate_library(engine, "C", 1)
        hidden_d = engine.state.players["D"].zones["library"][-1]
        hidden_d_ref = engine.state.cards[hidden_d].ref

        results = mill_player_batch(
            engine,
            (
                MillRequest("A", "B", 2, "each-mill"),
                MillRequest("A", "C", 3, "each-mill"),
            ),
        )
        self.assertEqual(("B", "C"), tuple(r.player for r in results))
        self.assertEqual(tuple(c.ref for c in top_b), results[0].refs)
        self.assertEqual(tuple(c.ref for c in top_c), results[1].refs)

        # Unmilled player's hidden library card remains hidden in projection.
        snapshot = StateProjector(self.db, engine.state)._snapshot("pilot:A")
        self.assertNotIn(hidden_d_ref, json.dumps(snapshot))

        # Batch validation rejects duplicate players before mutation.
        before = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(GameRuleError, "distinct players"):
            mill_player_batch(
                engine,
                (
                    MillRequest("A", "D", 1, "dup"),
                    MillRequest("A", "D", 1, "dup"),
                ),
            )
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_701_17a_forwards_cr_404_3_graveyard_orders_and_fails_closed(self) -> None:
        session = self.session(70117703)
        engine = session.engine
        top_first = self.isolate_library(engine, "B", 3)
        a, b, c = (card.object_id for card in top_first)

        # require_graveyard_order=True without explicit orders raises before mutation.
        before = authoritative_state_hash(engine.state)
        plan = prepare_mill(engine, MillRequest("A", "B", 3, "cr-404-3-check"))
        with self.assertRaises(GraveyardArrivalChoiceRequired) as raised:
            commit_mill(engine, plan, require_graveyard_order=True)
        self.assertEqual(before, authoritative_state_hash(engine.state))

        # Explicit bottom-to-top owner order is honored cleanly on commit_mill.
        chosen_refs = (top_first[2].ref, top_first[0].ref, top_first[1].ref)
        chosen_orders = raised.exception.orders.submit("B", chosen_refs)
        result = commit_mill(
            engine,
            plan,
            graveyard_orders=chosen_orders,
            require_graveyard_order=True,
        )
        self.assertEqual(3, result.actual_count)
        self.assertEqual([c, a, b], engine.state.players["B"].zones["graveyard"][-3:])

        # Explicit multi-owner order is also honored in mill_player_batch.
        top_c = self.isolate_library(engine, "C", 2)
        top_d = self.isolate_library(engine, "D", 2)
        batch_requests = (
            MillRequest("A", "C", 2, "cr-404-3-batch"),
            MillRequest("A", "D", 2, "cr-404-3-batch"),
        )
        with self.assertRaises(GraveyardArrivalChoiceRequired) as batch_raised:
            mill_player_batch(engine, batch_requests, require_graveyard_order=True)
        orders = batch_raised.exception.orders
        reversed_by_owner = {
            "C": (top_c[1].ref, top_c[0].ref),
            "D": (top_d[1].ref, top_d[0].ref),
        }
        while orders.current_group is not None:
            owner = orders.current_group.owner
            orders = orders.submit(owner, reversed_by_owner[owner])
        batch = mill_player_batch(
            engine,
            batch_requests,
            graveyard_orders=orders,
            require_graveyard_order=True,
        )
        self.assertEqual((2, 2), (batch[0].actual_count, batch[1].actual_count))
        self.assertEqual(
            [top_c[1].object_id, top_c[0].object_id],
            engine.state.players["C"].zones["graveyard"][-2:],
        )
        self.assertEqual(
            [top_d[1].object_id, top_d[0].object_id],
            engine.state.players["D"].zones["graveyard"][-2:],
        )

    def test_120_audit_unrepresented_source_fallback_still_active(self) -> None:
        # Confirms CR 120.1/120.2/120.2b blocker is NOT stale: handle-less
        # off-stack calls still produce unrepresented:{ref} with unknown characteristics.
        session = self.session(120001)
        engine = session.engine
        snap = source_snapshot(engine, "missing-delayed-source", controller="A")
        self.assertTrue(snap.object_id.startswith("unrepresented:"))
        self.assertFalse(snap.characteristics_known)


if __name__ == "__main__":
    unittest.main()
