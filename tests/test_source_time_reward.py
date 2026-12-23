"""CR 608.2h and 400.7. End-step counter reward from the original permanent."""

import unittest

from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import TURN_STEPS
from quorune.rules.capabilities import load_default_capability_registry
from native_database_fixture import native_database_teardown


class SourceTimeRewardTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("End step", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40),
        ], ["Isamaru, Hound of Konda"])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def end_step(self, count, *, active="A", removal=False):
        game = self.session(688400 + count)
        engine = game.engine
        source = self.add(engine, "Kes, Evolving Telepath", seat="A")
        self.assert_closed(game, source)
        if count:
            source.counters["time"] = count
        spell = self.add(engine, "Unsummon", zone="hand", seat="B") if removal else None
        self.prepare(game, active=active)
        if removal:
            game.state.players["B"].mana_pool["U"] = 1
        engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.phase_index = TURN_STEPS.index(("ending", "end_step"))
        engine._enter_step()
        engine.pump()
        self.checkpoint(game)
        return game, source, spell

    def test_controller_places_counter_then_draws_and_sacrifices_at_nine(self):
        for n in (0, 7, 8, 9):
            with self.subTest(initial=n):
                game, source, _ = self.end_step(n)
                before = len(game.state.players["A"].zones["hand"])
                self.assertEqual(1, len(game.state.stack))
                self.resolve_top(game)
                self.assertEqual(before + n + 1, len(game.state.players["A"].zones["hand"]))
                result = game.state.cards[source.object_id]
                self.assertEqual("graveyard" if n >= 8 else "battlefield", result.zone)
                if n < 8:
                    self.assertEqual(n + 1, result.counters["time"])
                self.replay(game, load=True)

    def test_no_trigger_on_another_end_step(self):
        game, _, _ = self.end_step(0, active="B")
        self.assertFalse(game.state.stack)

    def test_departure_in_response_uses_last_known_counters(self):
        game, source, spell = self.end_step(3, removal=True)
        self.cast_for(game, "B", spell, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        before = len(game.state.players["A"].zones["hand"])
        self.resolve_top(game)
        self.assertEqual(before + 3, len(game.state.players["A"].zones["hand"]))
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.replay(game, load=True)
