"""CR 702.123 and 603.2: a live static grant supplies separate Fabricate triggers."""
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class CaythFabricateGrantTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "cayth.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([
            fixtures / "cayth-famed-mechanist-cards.json",
            fixtures / "targeted-same-turn-graveyard-return-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Fabricate grant", [DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                                DeckEntry("Plains", 30)], ["Isamaru, Hound of Konda"],
        )

    def test_full_oracle_grants_a_separate_source_spanned_fabricate_trigger(self):
        card = self.db.lookup("Cayth, Famed Mechanist")
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        printed, granted = (node for node in ir.faces[0].nodes if node.event == "permanent.enter.self")
        self.assertEqual(("triggered_ability", "granted_triggered_ability"), (printed.kind, granted.kind))
        self.assertEqual(({"op": "fabricate", "amount": 1},), granted.effects)
        self.assertEqual(2, granted.span.line)
        changed = replace(card, oracle_text=card.oracle_text.replace("have fabricate 1", "have fabricate 0"))
        self.assertNotEqual("exact", compile_oracle_card(
            changed, capability_registry=self.registry, capability_profile="commander_review",
        ).status)

    def choose_counter(self, game):
        pending = self.resolve(game)
        self.assertEqual("semantic.choice", pending.kind)
        self.assertEqual(["pilot:A"], game.pending_principals())
        command = {"action_id": "choose", "choice": "counter"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)

    def test_cayth_and_each_nontoken_receive_one_trigger_and_tokens_do_not(self):
        game = self.session(70212321)
        cayth = self.add(game.engine, "Cayth, Famed Mechanist", zone="hand")
        bear = self.add(game.engine, "Grizzly Bears", zone="hand")
        army = self.add(game.engine, "Raise the Alarm", zone="hand")
        for card in (cayth, bear, army):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 3, "U": 1, "R": 1, "W": 2, "G": 1})
        self.checkpoint(game)

        self.cast_for(game, "A", cayth, reserve={"C": 2, "W": 1, "G": 1})
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, cayth))
        self.assertEqual(0, game.state.cards[cayth.object_id].counters.get("+1/+1", 0))
        self.choose_counter(game)
        self.assertEqual(1, game.state.cards[cayth.object_id].counters["+1/+1"])

        self.cast_for(game, "A", bear, reserve={"C": 1, "W": 1})
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, bear))
        game = self.replay(game, load=True)
        self.choose_counter(game)
        self.assertEqual(1, game.state.cards[bear.object_id].counters["+1/+1"])

        self.cast_for(game, "A", army)
        self.assertIsNone(self.resolve(game))
        tokens = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual(2, len(tokens))
        self.assertFalse(any(token.counters for token in tokens))
        self.replay(game, load=True)
