"""Athreos returns the actual post-departure incarnation of a creature with a coin."""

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
from quorune.rules.enchanted_departure_events import coin_departure_condition, enchanted_departure_return_node_capabilities
from quorune.rules.enchanted_departure_return import COIN_DEPARTURE_RETURN_CAPABILITY
from scripts.build_test_database import build_fixture_database


ATHREOS = "Athreos, Shroud-Veiled"


class AthreosShroudVeiledTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "athreos-shroud-veiled-cards.json"]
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
        path = folder / "athreos-shroud-veiled.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(ATHREOS, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_athreos_returns_the_exact_died_or_exiled_creature_and_ignores_a_later_move(self):
        scenarios = (("Doom Blade", "graveyard", False), ("Swords to Plowshares", "exile", False),
                     ("Doom Blade", "graveyard", True))
        for index, (name, destination, moved_again) in enumerate(scenarios):
            with self.subTest(destination=destination, moved_again=moved_again):
                game = self.session(400710 + index)
                source = self.add(game.engine, ATHREOS, ref="coin-observer")
                creature = self.add(game.engine, "Grizzly Bears", seat="B", ref="coin-bearing-bear")
                creature.counters["coin"] = 1
                creature.counters["other"] = 1
                original = creature.logical_object_id
                removal = self.add(game.engine, name, zone="hand", ref="coin-removal")
                response = self.add(game.engine, "Cremate", seat="C", zone="hand", ref="coin-departure-response")
                for card in (source, removal, response):
                    self.assert_closed(game, card)
                self.prepare(game, mana={"C": 1, "B": 1, "W": 1})
                game.state.players["C"].mana_pool["B"] = 1
                self.checkpoint(game)
                self.cast_for(game, "A", removal, [creature.ref])
                self.resolve_top(game)
                arrived = game.state.cards[creature.object_id]
                self.assertEqual(destination, arrived.zone)
                self.assertNotEqual(original, arrived.logical_object_id)
                self.assertFalse(arrived.counters)
                trigger, = tuple(game.state.stack)
                self.assertEqual((source.object_id, "A", ()),
                                 (trigger.source_object_id, trigger.controller, tuple(trigger.targets)))
                self.assertIn("coin", trigger.context["counter_names"])
                if moved_again:
                    self.cast_for(game, "C", response, [arrived.ref])
                    self.resolve_top(game)
                    self.assertEqual("exile", game.state.cards[creature.object_id].zone)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                live = game.state.cards[creature.object_id]
                self.assertEqual("B", live.owner)
                self.assertEqual("exile" if moved_again else "battlefield", live.zone)
                if not moved_again:
                    self.assertEqual("A", live.controller)
                self.replay(game, load=True)

    def test_athreos_rejects_changed_counter_bound_departure_and_result_wire(self):
        card = self.db.lookup(ATHREOS, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status)
        node, = (node for node in ir.faces[0].nodes if COIN_DEPARTURE_RETURN_CAPABILITY in node.capability_dependencies)
        self.assertEqual(coin_departure_condition(), node.event_condition)
        self.assertIsNone(node.target_schema)
        for old, new in (("with a coin counter", "with a charge counter"),
                         ("is put into exile", "is returned to hand"),
                         ("under your control", "under its owner's control")):
            changed = compile_oracle_card(replace(card, oracle_text=card.oracle_text.replace(old, new)), **options)
            self.assertFalse(any(COIN_DEPARTURE_RETURN_CAPABILITY in ability.capability_dependencies
                                 for face in changed.faces for ability in face.nodes))
        effect, = node.effects
        self.assertEqual((), enchanted_departure_return_node_capabilities(
            ({**effect, "schema_version": True},), target_schema=None,
        ))
