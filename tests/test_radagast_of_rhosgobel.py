"""The first qualifying creature receives both ordinary casting permissions."""

import scenario_protocol_fixture as scenario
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
from quorune.semantic_runtime.static_cast_rules import (
    FIRST_CREATURE_TIMING_COST_CAPABILITY, static_cast_descriptor_variant_dependencies,
)
from scripts.build_test_database import build_fixture_database


RADAGAST = "Radagast of Rhosgobel"


class RadagastOfRhosgobelTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "radagast-of-rhosgobel-cards.json"]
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
        path = folder / "radagast-of-rhosgobel.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(RADAGAST, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_radagast_keeps_both_first_creature_benefits_after_a_noncreature_on_an_opponent_turn(self):
        game = self.session(6010205)
        source = self.add(game.engine, RADAGAST, ref="radagast-original")
        first = self.add(game.engine, "Giant Spider", zone="hand", ref="radagast-first-creature")
        second = self.add(game.engine, "Giant Spider", zone="hand", ref="radagast-second-creature")
        viper = self.add(game.engine, "Ambush Viper", zone="hand", ref="radagast-printed-flash")
        noncreature = self.add(game.engine, "Cremate", zone="hand", ref="radagast-earlier-instant")
        public = self.add(game.engine, "Plains", seat="B", zone="graveyard", ref="radagast-earlier-target")
        for card in (source, first, viper, noncreature):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, active="B", actor="A", mana={"C": 8, "B": 1, "G": 2})
        self.cast_for(game, "A", noncreature, [public.ref])
        self.resolve_top(game)
        self.assertEqual("B", game.state.active_player)
        game = self.replay(game, load=True)
        before = sum(game.state.players["A"].mana_pool.values())
        self.cast_for(game, "A", first, reserve={"G": 1})
        self.assertEqual(2, before - sum(game.state.players["A"].mana_pool.values()))
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[first.object_id].zone)

        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertNotIn(f"cast:{second.ref}", {row["id"] for row in actions})
        before = sum(game.state.players["A"].mana_pool.values())
        self.cast_for(game, "A", viper)
        self.assertEqual(2, before - sum(game.state.players["A"].mana_pool.values()))
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[viper.object_id].zone)
        self.replay(game, load=True)

    def test_radagast_kills_mismatched_spell_ordinal_controller_and_adjustment_mutations(self):
        card = self.db.lookup(RADAGAST, fuzzy=False)
        opts = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **opts)
        self.assertEqual("exact", ir.status)
        node, = (node for node in ir.faces[0].nodes if FIRST_CREATURE_TIMING_COST_CAPABILITY in node.capability_dependencies)
        descriptor, = node.handlers
        self.assertIn(FIRST_CREATURE_TIMING_COST_CAPABILITY, static_cast_descriptor_variant_dependencies(descriptor))
        for old, new in (("first creature", "second creature"), ("{2} less", "{1} less"),
                         ("you cast", "each player casts")):
            changed = compile_oracle_card(replace(card, oracle_text=card.oracle_text.replace(old, new)), **opts)
            self.assertFalse(any(FIRST_CREATURE_TIMING_COST_CAPABILITY in ability.capability_dependencies
                                 for face in changed.faces for ability in face.nodes))
        with self.assertRaisesRegex(ValueError, "original controller"):
            static_cast_descriptor_variant_dependencies({**descriptor, "player_scope": "all_players"})
