"""CR 608.2h. Count tapped artifacts controlled by the chosen player at resolution."""

from copy import deepcopy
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
from quorune.rules.target_player_query_amounts import target_player_query_node_capabilities
from scripts.build_test_database import build_fixture_database


class TappedPermanentLossTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "tapped-loss.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/independent-target-clause-cards.json",
            ROOT / "tests/fixtures/target-tapped-permanent-loss-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Count at resolution", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_same_target_owns_quantity_and_loss(self):
        source = self.db.lookup("Burden of Greed")
        kwargs = dict(capability_registry=self.registry, capability_profile="commander_review")
        ir = compile_oracle_card(source, **kwargs)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        effect, = node.effects
        self.assertTrue(target_player_query_node_capabilities(effects=node.effects, target_schema=node.target_schema))
        wrong = deepcopy(effect)
        wrong["player"] = "$controller"
        self.assertFalse(target_player_query_node_capabilities(effects=(wrong,), target_schema=node.target_schema))
        for near in ("they own", "another player controls"):
            changed = replace(source, oracle_text=source.oracle_text.replace("they control", near))
            self.assertNotEqual("exact", compile_oracle_card(changed, **kwargs).status)

    def test_tapped_artifact_removed_in_response_no_longer_counts(self):
        for bounce in (False, True):
            with self.subTest(bounce=bounce):
                game = self.session(60825000 + bounce)
                spell = self.add(game.engine, "Burden of Greed", zone="hand")
                tapped = self.add(game.engine, "Phyrexian Walker", seat="C", ref="counted")
                self.add(game.engine, "Phyrexian Walker", seat="C", ref="untapped")
                other = self.add(game.engine, "Phyrexian Walker", seat="D", ref="other")
                land = self.add(game.engine, "Plains", seat="C")
                response = self.add(game.engine, "Boomerang", seat="B", zone="hand")
                self.add(game.engine, "Island", seat="B", ref="blue-first")
                self.add(game.engine, "Island", seat="B", ref="blue-second")
                self.assert_closed(game, spell)
                self.prepare(game, mana={"B": 1, "C": 3})
                tapped.tapped = other.tapped = land.tapped = True
                self.checkpoint(game)
                before = authoritative_state_hash(game.state)
                result = game.act("pilot:A", {"action_id": "cast:" + spell.ref,
                                             "targets": [tapped.ref], "pay": "auto"})
                self.assertFalse(result.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.cast(game, "A", spell, ["C"])
                if bounce:
                    self.cast(game, "B", response, [tapped.ref])
                    self.resolve_top(game)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(40 if bounce else 39, game.state.players["C"].life)
                self.assertEqual(40, game.state.players["D"].life)
                self.replay(game, load=True)
