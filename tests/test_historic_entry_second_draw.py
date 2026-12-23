"""CR 700.6 and the 2026-10-07 Seek out rulings through real trigger placement."""

import scenario_protocol_fixture as scenario
import unittest

from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from native_database_fixture import native_database_teardown


class HistoricEntrySecondDrawTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Historic entry", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def scene(self):
        game = self.session(700606)
        # The first draw precedes control of the permanent with Seek out.
        game.engine.draw("A", private=True)
        source = self.add(game.engine, "Jean-Luc Picard, Luminary", zone="hand", ref="observer")
        golem = self.add(game.engine, "Obsianus Golem", zone="hand")
        ship = self.add(game.engine, "Spacecraft Illusion", seat="B")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 7, "U": 1, "R": 1, "W": 1})
        self.cast(game, "A", source)
        self.resolve_top(game)
        self.assertFalse(game.state.stack)
        self.cast(game, "A", golem)
        self.resolve_top(game)
        self.assertEqual(1, len(game.state.stack))
        before = len(game.state.players["A"].zones["hand"])
        self.resolve_top(game)
        self.assertEqual(before + 1, len(game.state.players["A"].zones["hand"]))
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        groups = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]["groups"]
        legal = {row["id"]: row["legal_refs"] for row in groups}
        self.assertNotIn(source.ref, legal["target_0"])
        self.assertIn(golem.ref, legal["target_0"])
        self.assertNotIn(golem.ref, legal["target_1"])
        self.assertIn(ship.ref, legal["target_1"])
        self.assertIn(ship.ref, legal["target_0"])
        return game, source, ship

    def test_second_draw_independent_optional_roles_and_shared_recipient(self):
        for creature, spacecraft in ((True, True), (False, True), (True, False), (False, False)):
            with self.subTest(creature=creature, spacecraft=spacecraft):
                game, source, ship = self.scene()
                before = authoritative_state_hash(game.state)
                denied = scenario.rejected_action_without_message(self, game.act, "pilot:A", {
                    "action_id": "choose", "targets": [{"group": "target_0", "ref": source.ref}],
                })
                self.assertEqual(before, authoritative_state_hash(game.state))
                targets = [
                    {"group": role, "ref": ship.ref}
                    for role, take in (("target_0", creature), ("target_1", spacecraft)) if take
                ]
                accepted = game.act("pilot:A", {"action_id": "choose", "targets": targets})
                self.assertTrue(accepted.ok, accepted.summary)
                self.resolve_top(game)
                counters = game.state.cards[ship.object_id].counters
                self.assertEqual(int(creature), counters.get("+1/+1", 0))
                self.assertEqual(2 * spacecraft, counters.get("charge", 0))
                self.replay(game, load=True)

    def test_only_second_controller_draw_on_an_opponents_turn_triggers(self):
        game = self.session(700607)
        self.add(game.engine, "Jean-Luc Picard, Luminary", ref="observer")
        golem = self.add(game.engine, "Obsianus Golem", seat="C")
        spells = [
            self.add(game.engine, "Reach Through Mists", zone="hand", ref=f"draw-{ordinal}")
            for ordinal in (1, 2, 3)
        ]
        scenario.prepare_checkpoint(self, game, active="B", mana={"U": 3})
        for ordinal, spell in enumerate(spells, 1):
            self.cast(game, "A", spell)
            self.resolve_top(game)
            if ordinal == 2:
                self.assertEqual("semantic.target", game.state.pending_decision.kind)
                result = scenario.accepted_action(self, game.act, "pilot:A", {
                    "action_id": "choose", "targets": [{"group": "target_0", "ref": golem.ref}],
                })
                self.resolve_top(game)
            self.assertEqual("priority", game.state.pending_decision.kind)
            self.assertFalse(game.state.stack)
            self.assertEqual(int(ordinal >= 2), game.state.cards[golem.object_id].counters.get("+1/+1", 0))
        self.replay(game, load=True)
