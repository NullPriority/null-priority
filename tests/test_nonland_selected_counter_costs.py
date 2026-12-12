"""An any-kind removal cost reads effective nonland characteristics at payment."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.activation.source_counter_choices import source_counter_payment_choices
from quorune.rules.activation_counter_cost import SourceCounterRemovalCost
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.selected_counter_costs import (
    SELECTED_PERMANENT_COUNTER_COST_CAPABILITY, selected_counter_runtime_dependencies,
)
from scripts.build_test_database import build_fixture_database


MERCHANT = "O'aka, Traveling Merchant"


class NonlandSelectedCounterCostTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "nonland-selected-counter-cost-cards.json"]
        for filename, names in support.items():
            document = json.loads((ROOT / "tests" / "fixtures" / filename).read_bytes())
            document["cards"] = [card for card in document["cards"] if card["name"] in names]
            assert names == {card["name"] for card in document["cards"]}
            ids = {card["oracle_id"] for card in document["cards"]}
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
            file = folder / filename
            file.write_text(json.dumps(document), encoding="utf-8")
            files.append(file)
        path = folder / "nonland-counter-cost.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(MERCHANT, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_oaka_pays_any_counter_from_a_nonland_permanent_and_rejects_lands_or_other_controllers(self):
        game = self.session(311720)
        merchant = self.add(game.engine, MERCHANT, ref="merchant-source")
        merchant.acquired_control_turn_count = -1
        artifact = self.add(game.engine, "Ornithopter", ref="merchant-eligible")
        arbor = self.add(game.engine, "Dryad Arbor", ref="merchant-creature-land")
        foreign = self.add(game.engine, "Ornithopter", seat="B", ref="merchant-foreign")
        artifact.counters.update({"+1/+1": 1, "charge": 1})
        arbor.counters["charge"] = 1
        foreign.counters["charge"] = 1
        self.assert_closed(game, merchant)
        self.prepare(game, mana={})
        self.checkpoint(game)
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in rows if row["id"].startswith(f"activate:{merchant.ref}:"))
        option = offer["choice_schema"]["source_counter_payment"]
        price = SourceCounterRemovalCost(None, 1, 2)
        allowed = source_counter_payment_choices(artifact, price)
        self.assertEqual({value.choice_id for value in allowed}, set(option["legal_values"]))
        chosen = next(value.choice_id for value in allowed if value.removals == (("charge", 1),))
        illegal = [source_counter_payment_choices(card, price)[0].choice_id for card in (arbor, foreign)]
        base = {"action_id": offer["id"], "pay": "auto"}
        before = authoritative_state_hash(game.state)
        for payment in illegal:
            result = game.act("pilot:A", {**base, "source_counter_payment": payment})
            self.assertFalse(result.ok, result.summary)
            self.assertEqual(before, authoritative_state_hash(game.state))
        hand_count = len(game.state.players["A"].zones["hand"])
        result = game.act("pilot:A", {**base, "source_counter_payment": chosen})
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(game.state.cards[merchant.object_id].tapped)
        self.assertEqual({"+1/+1": 1}, game.state.cards[artifact.object_id].counters)
        self.assertEqual({"charge": 1}, game.state.cards[arbor.object_id].counters)
        self.assertEqual({"charge": 1}, game.state.cards[foreign.object_id].counters)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(hand_count + 1, len(game.state.players["A"].zones["hand"]))
        self.replay(game, load=True)

    def test_oaka_rejects_widening_the_compiled_cost_to_any_permanent(self):
        row = self.db.lookup(MERCHANT, fuzzy=False)
        ir = compile_oracle_card(row, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status)
        node, = ir.faces[0].nodes
        self.assertIn(SELECTED_PERMANENT_COUNTER_COST_CAPABILITY, node.capability_dependencies)
        price = node.cost
        choice, = price["choices"]
        self.assertEqual("nonland permanent", choice["t"])
        program = SimpleNamespace(event="activate", active_zone="battlefield", cost_schema=price,
                                  capability_dependencies=node.capability_dependencies)
        self.assertIn(SELECTED_PERMANENT_COUNTER_COST_CAPABILITY, selected_counter_runtime_dependencies(program))
        program.cost_schema = {**price, "choices": [{**choice, "t": "permanent"}]}
        with self.assertRaisesRegex(ValueError, "nonland qualification"):
            selected_counter_runtime_dependencies(program)
