"""B8 Wave 1 direct positive + contrary witnesses for CR 601/604/605 rules."""
from __future__ import annotations

import unittest

from common import find_fixture_card, keep_all, load_assets, make_session
from quorune.abilities import parse_activated_abilities
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash


class RulesB8Wave1Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls._prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls):
        cls._prepared_rules_by_players.clear()
        cls.db.close()

    def _make_engine(self, seed: int):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=2,
            seed=seed,
            prepared_rules_by_players=self._prepared_rules_by_players,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.stack.clear()
        engine.state.priority_player = "A"
        engine.state.priority_passes = []
        return engine

    def test_b8_601_2i_failed_cast_does_not_trigger_cast_trigger_or_mutate_stack(self):
        engine = self._make_engine(6012901)
        sai = find_fixture_card(engine, "A", "Sai, Master Thopterist")
        ring = find_fixture_card(engine, "A", "Sol Ring")
        engine.move_card(sai.object_id, "battlefield", controller="A", log=False)
        engine.move_card(ring.object_id, "hand", log=False)
        for color in list(engine.state.players["A"].mana_pool):
            engine.state.players["A"].mana_pool[color] = 0
        before_hash = authoritative_state_hash(engine.state)
        start_event = engine.state.event_sequence

        with self.assertRaises(GameRuleError):
            engine._cast("A", {"card": ring.ref, "pay": "auto"})

        self.assertEqual(before_hash, authoritative_state_hash(engine.state))
        self.assertEqual([], engine.state.stack)
        self.assertEqual("hand", ring.zone)
        emitted = [
            ev.code
            for ev in engine.state.events
            if ev.event_id > start_event and ev.code in {"stack.cast", "stack.trigger"}
        ]
        self.assertEqual([], emitted)

    def test_b8_601_2h_partial_mana_payment_rejected_without_partial_drain(self):
        engine = self._make_engine(6012801)
        island = find_fixture_card(engine, "A", "Island")
        ring = find_fixture_card(engine, "A", "Sol Ring")
        engine.move_card(island.object_id, "battlefield", controller="A", log=False)
        engine.move_card(ring.object_id, "hand", log=False)
        for color in list(engine.state.players["A"].mana_pool):
            engine.state.players["A"].mana_pool[color] = 0
        engine.state.players["A"].mana_pool["U"] = 1
        engine._issue_priority("A")
        capability = engine.permissions.capability_for("pilot:A")
        self.assertIsNotNone(capability)
        before_hash = authoritative_state_hash(engine.state)

        result = engine.try_submit(
            token=capability.token,
            principal="pilot:A",
            action="cast",
            payload={
                "card": ring.ref,
                "pay": "manual",
                "mana": [],
                "payment": {},
            },
        )
        self.assertFalse(result.ok)
        self.assertEqual(before_hash, authoritative_state_hash(engine.state))
        self.assertFalse(engine.state.cards[island.object_id].tapped)
        self.assertEqual(1, engine.state.players["A"].mana_pool["U"])
        self.assertEqual("hand", engine.state.cards[ring.object_id].zone)

    def test_b8_604_4_equipment_reattach_moves_static_abilities_exclusively(self):
        engine = self._make_engine(6040401)
        greaves = find_fixture_card(engine, "A", "Lightning Greaves")
        mishra = find_fixture_card(engine, "A", "Mishra, Eminent One")
        engineer = find_fixture_card(engine, "A", "Goblin Engineer")
        for card in (greaves, mishra, engineer):
            engine.move_card(card.object_id, "battlefield", controller="A", log=False)

        def _equip(target):
            engine.permissions.invalidate_current()
            engine.state.pending_decision = None
            engine.state.active_player = "A"
            engine.state.phase = "precombat_main"
            engine.state.step = "main"
            engine.state.stack.clear()
            engine.state.priority_player = "A"
            engine.state.priority_passes = []
            engine._activate(
                "A",
                {"source": greaves.ref, "ability": "ab2", "targets": [target.ref]},
            )
            engine.permissions.invalidate_current()
            engine.state.pending_decision = None
            engine.state.priority_player = None
            engine._prepare_stack_resolution()

        _equip(mishra)
        mishra_kw = engine._effective_card_data(mishra)["keywords"]
        engineer_kw = engine._effective_card_data(engineer)["keywords"]
        self.assertIn("Haste", mishra_kw)
        self.assertIn("Shroud", mishra_kw)
        self.assertNotIn("Haste", engineer_kw)
        self.assertNotIn("Shroud", engineer_kw)

        _equip(engineer)
        mishra_kw_after = engine._effective_card_data(mishra)["keywords"]
        engineer_kw_after = engine._effective_card_data(engineer)["keywords"]
        self.assertNotIn("Haste", mishra_kw_after)
        self.assertNotIn("Shroud", mishra_kw_after)
        self.assertIn("Haste", engineer_kw_after)
        self.assertIn("Shroud", engineer_kw_after)
        self.assertEqual(engineer.object_id, greaves.attached_to)

    def test_b8_605_1a_and_605_2_mana_ability_classification_matrix(self):
        positive_cases = (
            "{T}: Add {G}.",
            "{T}: Add {G} for each creature you control.",
        )
        for text in positive_cases:
            with self.subTest(positive=text):
                ab = parse_activated_abilities(card_name="Pos", oracle_text=text)[0]
                self.assertTrue(ab.mana_ability)

        negative_cases = (
            "{T}: Target player adds {G}.",
            "+1: Add {G}.",
            "{T}: Draw a card.",
            "Mill a card, {T}: Add {C}.",
            "{T}: Add {C}, then draw a card.",
        )
        for text in negative_cases:
            with self.subTest(negative=text):
                ab = parse_activated_abilities(card_name="Neg", oracle_text=text)[0]
                self.assertFalse(ab.mana_ability)

        engine = self._make_engine(6050201)
        island = find_fixture_card(engine, "A", "Island")
        engine.move_card(island.object_id, "battlefield", controller="A", log=False)
        island.tapped = True
        ab = engine._activated_abilities(island)[0]
        self.assertTrue(ab.mana_ability)
        self.assertEqual(
            ("unavailable", "source_tapped"),
            engine._ability_availability("A", island, ab),
        )
