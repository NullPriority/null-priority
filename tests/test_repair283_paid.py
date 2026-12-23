import scenario_protocol_fixture as scenario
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


class ZonePriceTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        source = fixtures / "entry-x-result-cards.json"
        bear = next(row for row in json.loads(source.read_text(encoding="utf8"))["cards"]
                    if row["name"] == "Grizzly Bears")
        card = dict(bear, name="Price Witness", oracle_id="00000000-0000-4000-8000-000002831073",
                    oracle_text="As an additional cost to cast this spell, exile X cards from your graveyard.\n"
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

    def test_exile_x_entry(self):
        game = self.session(1073279)
        card = self.add(game.engine, "Price Witness", zone="hand")
        costs = [self.add(game.engine, "Grizzly Bears", zone="graveyard", ref=f"cost-{i}") for i in range(2)]
        scenario.prepare_checkpoint(self, game, card, mana={"C": 1, "G": 1})
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        row = next(r for r in actions if r.get("card") == card.ref)
        command = {"action_id": row["id"], "pay": "auto", "exile_cards": [c.ref for c in costs]}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", dict(command, x=1)).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", dict(command, x=2))
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(["exile", "exile"], [game.state.cards[c.object_id].zone for c in costs])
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

    def test_ambiguous_producer(self):
        from types import SimpleNamespace
        from quorune.compiler.permanent_additional_cost_nodes import permanent_announced_x_price

        clause = "As an additional cost to cast this spell, discard X cards."
        record = SimpleNamespace(faces=(), mana_cost="{G}", oracle_text=clause)
        price = permanent_announced_x_price(record)
        self.assertEqual("discard_cards", price.specification.choice_field)
        record.mana_cost = "{X}{G}"
        self.assertIsNone(permanent_announced_x_price(record))
        record.mana_cost = "{G}"
        record.oracle_text += "\nAs an additional cost to cast this spell, pay X life."
        self.assertIsNone(permanent_announced_x_price(record))
