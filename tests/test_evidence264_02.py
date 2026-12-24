"""Multiplayer activation and initiative boundaries for the November rules."""

import unittest

from common import find_fixture_card, keep_all, load_assets, make_session
from quorune.errors import GameRuleError
from quorune.initiative_model import INHERENT_INITIATIVE_VENTURE
from quorune.initiative_runtime import _take_initiative, initiative_upkeep_triggers
from quorune.record import authoritative_state_hash


class MultiplayerBoundaries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.left, cls.right = load_assets()
        cls.addClassCleanup(cls.db.close)

    def engine(self, seed):
        game = make_session(self.db, self.left, self.right, players=4, seed=seed)
        keep_all(game)
        engine = game.engine
        engine.permissions.invalidate_current()
        state = game.state
        state.pending_decision = None
        state.active_player = state.priority_player = "A"
        state.phase, state.step = "precombat_main", "main"
        state.priority_passes = []
        self.assertFalse(state.stack)
        return engine

    def test_foreign_pool_cannot_pay_then_activator_alone_is_charged(self):
        engine = self.engine(2640201)
        state = engine.state
        top = find_fixture_card(engine, "A", "Sensei's Divining Top")
        engine.move_card(top.object_id, "battlefield", controller="A", tapped=False, log=False)
        state.players["B"].mana_pool["C"] = 3
        request = {"source": top.ref, "ability": "ab1", "pay": "auto"}
        before = authoritative_state_hash(state)
        with self.assertRaisesRegex(GameRuleError, "not currently payable"):
            engine._activate("A", request)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        state.players["A"].mana_pool["C"] = 1
        engine._activate("A", request)
        self.assertEqual([0, 3, 0, 0], [state.players[p].mana_pool["C"] for p in "ABCD"])
        item, = state.stack
        self.assertEqual(("A", top.object_id), (item.controller, item.source_object_id))

    def test_same_mana_source_changes_availability_after_use(self):
        engine = self.engine(2640202)
        island = find_fixture_card(engine, "A", "Island")
        engine.move_card(island.object_id, "battlefield", controller="A", tapped=False, log=False)
        ability = engine._activated_abilities(island)[0]
        self.assertTrue(ability.mana_ability)
        request = {"source": island.ref, "ability": ability.ability_id}
        engine._activate("A", request)
        self.assertEqual(1, engine.state.players["A"].mana_pool["U"])
        self.assertFalse(engine.state.stack)
        current = engine._activated_abilities(island)[0]
        self.assertTrue(current.mana_ability)
        self.assertEqual(("unavailable", "source_tapped"), engine._ability_availability("A", island, current))
        before = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(GameRuleError, "source_tapped"):
            engine._activate("A", request)
        self.assertEqual(before, authoritative_state_hash(engine.state))

    @staticmethod
    def ventures(engine):
        return [(item.controller, item.source_object_id)
                for batch in engine.state.pending_trigger_batches for group in batch.groups
                for item in group.items if item.to_dict().get("semantic_key") == INHERENT_INITIATIVE_VENTURE]

    def test_acquisition_retake_and_transfer_preserve_waiting_controllers(self):
        engine = self.engine(2640203)
        self.assertIsNone(engine.state.initiative)
        for seat in "ABCD":
            self.assertEqual((), initiative_upkeep_triggers(engine, seat))
        for seat, count in (("B", 1), ("B", 2), ("D", 3)):
            _take_initiative(engine, seat, reason="acquisition before trigger placement")
            self.assertEqual(seat, engine.state.initiative)
            self.assertCountEqual([(p, None) for p in "BBD"[:count]], self.ventures(engine))
            upkeep = [item for player in "ABCD" for item in initiative_upkeep_triggers(engine, player)]
            self.assertEqual([(seat, None, INHERENT_INITIATIVE_VENTURE)],
                             [(item.controller, item.source_object_id, item.semantic_key) for item in upkeep])

    def test_departure_batch_skips_leaving_seats_and_preserves_surviving_holder(self):
        for holder, leaving, successor in (
            ("C", ("B",), "C"),
            ("C", ("C",), "A"),
            ("A", ("A", "B"), "C"),
            ("B", ("B", "A"), "C"),
            ("D", ("A", "B"), "D"),
        ):
            with self.subTest(holder=holder, leaving=leaving):
                engine = self.engine(2640204)
                engine.state.initiative = holder
                engine._eliminate_players(leaving, reason="simultaneous losses")
                self.assertEqual(successor, engine.state.initiative)
                self.assertEqual([(successor, None)] if holder in leaving else [], self.ventures(engine))
                self.assertEqual([successor] if holder in leaving else [],
                                 [e.actor for e in engine.state.events if e.code == "initiative.taken"])
