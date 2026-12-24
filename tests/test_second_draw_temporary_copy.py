"""Second-draw token copies carry copiable exceptions and a delayed exile."""

import scenario_protocol_fixture as scenario
import unittest

from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from native_database_fixture import native_database_teardown


class SecondDrawTemporaryCopyTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Temporary copy", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_copy_legendary_creature_after_first_draw_and_exile_only_the_copy(self):
        game = self.session(707909)
        game.engine.draw("A", private=True)
        source = self.add(game.engine, "Reg Barclay, Fidgety Fantasist", ref="observer")
        model = self.add(game.engine, "Isamaru, Hound of Konda", ref="model")
        model.tapped = True
        model.counters["+1/+1"] = 2
        self.add(game.engine, "Obsianus Golem", ref="alternative")
        foreign = self.add(game.engine, "Obsianus Golem", seat="B", ref="foreign")
        spell = self.add(game.engine, "Reach Through Mists", zone="hand")
        scenario.prepare_checkpoint(self, game, source, mana={"U": 1})
        self.cast(game, "A", spell)
        self.resolve_top(game)
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        before = authoritative_state_hash(game.state)
        for bad in (source, foreign):
            self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": [bad.ref]}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "targets": [model.ref]})
        self.resolve_top(game)
        token, = (card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield")
        self.assertFalse(token.tapped)
        self.assertFalse(token.counters)
        row = game.engine._public_object_query_result(token)
        self.assertEqual({"artifact", "creature"}, set(row.types))
        self.assertNotIn("legendary", row.supertypes)
        self.assertEqual({"dog", "illusion"}, set(row.subtypes))
        self.assertIn("haste", row.keywords)
        self.assertEqual((2, 2), (row.effective_power, row.effective_toughness))
        game = self.replay(game, load=True)
        self.until(game, lambda current: current.state.step == "end_step")
        self.resolve_top(game)
        self.assertFalse(any(card.is_token and card.zone == "battlefield" for card in game.state.cards.values()))
        self.assertEqual("battlefield", game.state.cards[model.object_id].zone)
        self.replay(game, load=True)
