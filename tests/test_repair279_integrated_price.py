import json
import tempfile
import unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.ravenous_model import EntryXInformation, ENTRY_X_FIELD
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class PriceTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        source = fixtures / "entry-x-result-cards.json"
        bear = next(row for row in json.loads(source.read_text(encoding="utf8"))["cards"]
                    if row["name"] == "Grizzly Bears")
        card = dict(bear, name="Price Witness", oracle_id="00000000-0000-4000-8000-000002791073",
                    oracle_text="As an additional cost to cast this spell, pay X life.\n"
                                "This creature enters with X +1/+1 counters on it.\n"
                                "When this creature enters, draw X cards.")
        extra = folder / "price.json"
        extra.write_text(json.dumps({"schema_version": 1, "cards": [card], "rulings": []}), encoding="utf8")
        path = folder / "prices.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", source, extra], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Prices", [DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 20)], ["Isamaru, Hound of Konda"])

    def test_activation_retry(self):
        game = self.session(118600)
        land = self.add(game.engine, "Plains")
        self.prepare(game, mana={})
        self.checkpoint(game)
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        row = next(r for r in actions if r.get("mana_ability") and land.ref in r["id"])
        command = {"action_id": row["id"], "pay": "auto"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", dict(command, declared_cost="")).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(game.state.cards[land.object_id].tapped)
        self.replay(game, load=True)

    def test_absent_and_zero(self):
        from types import SimpleNamespace
        from quorune.rules.activation.model import ActivationProposalError
        from quorune.rules.activation.proposal import validate_activation_price

        for price in (None, "", " "):
            with self.assertRaises(ActivationProposalError) as caught:
                validate_activation_price(None, SimpleNamespace(ability_id="fixture:ability", cost_text=price, compiled_cost=True))
            self.assertEqual("missing_activation_price", caught.exception.reason)
        for price in ("{0}", "{T}"):
            validate_activation_price(None, SimpleNamespace(ability_id="fixture:ability", cost_text=price, compiled_cost=True))

    def test_life_x_entry(self):
        game = self.session(1073279)
        card = self.add(game.engine, "Price Witness", zone="hand")
        self.assert_closed(game, card)
        self.prepare(game, mana={"C": 1, "G": 1})
        self.checkpoint(game)
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        row = next(r for r in actions if r.get("card") == card.ref)
        command = {"action_id": row["id"], "pay": "auto"}
        before = authoritative_state_hash(game.state)
        life = game.state.players["A"].life
        self.assertFalse(game.act("pilot:A", dict(command, x=life + 1)).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", dict(command, x=2))
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(life - 2, game.state.players["A"].life)
        self.assertEqual(2, game.state.stack[-1].x_value)
        self.resolve_top(game)
        self.assertEqual(2, game.state.cards[card.object_id].counters["+1/+1"])
        info = EntryXInformation.from_dict(game.state.stack[-1].context[ENTRY_X_FIELD])
        self.assertEqual((card.object_id, 2), (info.object_id, info.amount))
        game = self.replay(game, load=True)
        draws = len(game.state.players["A"].draw_history)
        self.resolve_top(game)
        self.assertEqual(draws + 2, len(game.state.players["A"].draw_history))
        self.replay(game, load=True)
