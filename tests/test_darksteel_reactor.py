"""A committed counter crosses Darksteel Reactor's ordinary state trigger."""

import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.state_trigger_model import PublicStateTriggerSpec, SOURCE_CHARGE_WIN_CAPABILITY, SOURCE_CHARGE_WIN_VERSION
from scripts.build_test_database import build_fixture_database


REACTOR = "Darksteel Reactor"


class DarksteelReactorTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "darksteel-reactor-cards.json"]
        for filename, names in support.items():
            document = json.loads((ROOT / "tests" / "fixtures" / filename).read_bytes())
            cards = [card for card in document["cards"] if card["name"] in names]
            assert names == {card["name"] for card in cards}
            ids = {card["oracle_id"] for card in cards}
            document["cards"] = cards
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
            file = folder / filename
            file.write_text(json.dumps(document), encoding="utf-8")
            files.append(file)
        path = folder / "darksteel-reactor.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(REACTOR, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def _wins(self, game, source):
        return tuple(item for item in game.state.stack if item.source_object_id == source.object_id
                     and item.context.get("event") == "state.condition")

    def test_darksteel_reactor_requeues_after_stifle_and_wins_after_its_counters_are_removed(self):
        game = self.session(6038020)
        source = self.add(game.engine, REACTOR, ref="reactor-original")
        source.counters["charge"] = 19
        progress = self.add(game.engine, "Contentious Plan", zone="hand", ref="reactor-proliferate")
        stifle = self.add(game.engine, "Stifle", seat="B", zone="hand", ref="reactor-stifle")
        hexmage = self.add(game.engine, "Vampire Hexmage", seat="B", ref="reactor-hexmage")
        for card in (source, progress, stifle, hexmage):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 1, "U": 1})
        game.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(game)
        self.assertFalse(self._wins(game, source))

        self.cast_for(game, "A", progress)
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        result = game.act("pilot:A", {"action_id": "choose", "objects": [source.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(20, game.state.cards[source.object_id].counters["charge"])
        first, = self._wins(game, source)
        self.assertIsNone(game.state.winner)

        self.cast_for(game, "B", stifle, [first.ref])
        self.resolve_top(game)
        retry, = self._wins(game, source)
        self.assertNotEqual(first.ref, retry.ref)
        self.priority(game, "B")
        actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        removal, = (action for action in actions if action["id"].startswith(f"activate:{hexmage.ref}:"))
        result = game.act("pilot:B", {"action_id": removal["id"], "targets": [source.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(game)
        self.assertEqual(0, game.state.cards[source.object_id].counters.get("charge", 0))
        self.assertEqual((retry.ref,), tuple(item.ref for item in self._wins(game, source)))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual("A", game.state.winner)
        self.replay(game, load=True)

    def test_darksteel_reactor_kills_threshold_counter_and_result_mutations(self):
        card = self.db.lookup(REACTOR, fuzzy=False)

        def compile_card(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

        ir = compile_card(card)
        self.assertEqual("exact", ir.status)
        trigger, = (node for node in ir.faces[0].nodes if node.event == "state.condition")
        self.assertIn(SOURCE_CHARGE_WIN_CAPABILITY, trigger.capability_dependencies)
        spec = PublicStateTriggerSpec.from_condition(trigger.event_condition)
        self.assertEqual((SOURCE_CHARGE_WIN_VERSION, 20, "charge"),
                         (spec.schema_version, spec.condition.amount, spec.condition.counter_name))
        for old, new in (("twenty", "nineteen"), ("charge counters", "lore counters"),
                         ("you win the game", "you draw a card")):
            mutation = replace(card, oracle_text=card.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_card(mutation).status)
        payload = spec.to_dict()
        with self.assertRaisesRegex(ValueError, "twenty"):
            PublicStateTriggerSpec.from_dict({**payload, "condition": {**payload["condition"], "amount": 19}})
