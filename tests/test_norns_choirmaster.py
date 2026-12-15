"""Commander entry and attack use the declared physical designation and current control."""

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
from quorune.rules.owned_commander_occurrences import CONTROLLED_CAPABILITY, controlled_commander_event_condition
from scripts.build_test_database import build_fixture_database


CHOIRMASTER = "Norn's Choirmaster"
PARTNERS = ("Rograkh, Son of Rohgahh", "Ishai, Ojutai Dragonspeaker")


class NornsChoirmasterTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = ROOT / "tests" / "fixtures" / "bound-effect-program-cards.json"
        document = json.loads(support.read_bytes())
        document["cards"] = [card for card in document["cards"] if card["name"] == "Generic Bound Plains"]
        assert len(document["cards"]) == 1
        ids = {card["oracle_id"] for card in document["cards"]}
        document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
        plains = folder / support.name
        plains.write_text(json.dumps(document), encoding="utf-8")
        path = folder / "choirmaster.sqlite3"
        build_fixture_database([ROOT / "tests" / "fixtures" / "norns-choirmaster-cards.json", plains], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(CHOIRMASTER, [
            *(DeckEntry(name, 1, "commander") for name in PARTNERS), DeckEntry("Generic Bound Plains", 30),
        ], list(PARTNERS))

    def test_norns_choirmaster_proliferates_for_own_entry_and_a_borrowed_commander_attack(self):
        game = self.session(311752)
        choir = self.add(game.engine, CHOIRMASTER)
        marker = self.add(game.engine, "Grizzly Bears", ref="choir-counter-holder")
        marker.acquired_control_turn_count = -1
        marker.counters["+1/+1"] = 1
        steal = self.add(game.engine, "Act of Treason", zone="hand", ref="choir-control")
        own, = (card for card in game.state.cards.values()
                if card.owner == "A" and card.is_commander and card.printed_name == PARTNERS[1])
        other, = (card for card in game.state.cards.values()
                  if card.owner == "B" and card.is_commander and card.printed_name == PARTNERS[0])
        game.engine.move_card(other.object_id, "battlefield", controller="B", log=False, semantic_events=False)
        self.assert_closed(game, choir)
        self.prepare(game, mana={"C": 4, "W": 1, "U": 1, "R": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", own)
        self.resolve_top(game)
        first, = [row for row in game.state.stack if row.source_object_id == choir.object_id]
        self.assertEqual(("permanent.enter", own.ref, "A"), (
            first.context["event"], first.context["card"], first.context["controller"],
        ))
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        result = game.act("pilot:A", {"action_id": "choose", "objects": [marker.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(2, game.state.cards[marker.object_id].counters["+1/+1"])
        self.cast_for(game, "A", steal, [other.ref])
        self.assertIsNone(self.resolve(game))
        borrowed = game.state.cards[other.object_id]
        self.assertEqual(("B", "A"), (borrowed.owner, borrowed.controller))
        self.attack(game, [(borrowed, "B"), (game.state.cards[marker.object_id], "C")])
        second, = [row for row in game.state.stack if row.source_object_id == choir.object_id]
        self.assertEqual((first.semantic_key, "creature.attacks", other.ref, "A"), (
            second.semantic_key, second.context["event"], second.context["card"], second.context["controller"],
        ))
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "choose", "objects": [marker.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(3, game.state.cards[marker.object_id].counters["+1/+1"])
        self.replay(game, load=True)

    def test_norns_choirmaster_rejects_owner_and_noncommander_grammar_mutations(self):
        row = self.db.lookup(CHOIRMASTER, fuzzy=False)

        def compile_card(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

        ir = compile_card(row)
        self.assertEqual("exact", ir.status)
        node, = (node for node in ir.faces[0].nodes if node.event == "permanent.enter")
        self.assertIn(CONTROLLED_CAPABILITY, node.capability_dependencies)
        self.assertEqual(controlled_commander_event_condition(), node.event_condition)
        for replacement in ("a legendary creature you control", "your commander"):
            mutated = replace(row, oracle_text=row.oracle_text.replace("a commander you control", replacement))
            self.assertFalse(any(CONTROLLED_CAPABILITY in n.capability_dependencies
                                 for f in compile_card(mutated).faces for n in f.nodes))
