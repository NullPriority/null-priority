from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.persistent_self_copy_trigger import NAMED_DINOSAUR_SELF_COPY_CAPABILITY
from scripts.build_test_database import build_fixture_database


CARD = "Sunfrill Imitator"


class NamedDinosaurSelfCopyTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "named-dinosaur-self-copy.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/named-dinosaur-self-copy-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Retained named Dinosaur copy", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_native_named_copy_clause_pins_target_and_fails_closed_without_owner(self):
        record = self.db.lookup(CARD, fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                result = compile_oracle_card(record, **options)
                self.assertEqual("exact", result.status, result.material_residuals)
                node, = result.faces[0].nodes
                self.assertIn(NAMED_DINOSAUR_SELF_COPY_CAPABILITY, node.capability_dependencies)
                self.assertEqual("creature.attacks", node.event)
                self.assertEqual(["dinosaur"], node.target_schema["subtypes_any"])
                wrong = replace(record, oracle_text=record.oracle_text.replace("target Dinosaur you control", "target Dinosaur"))
                self.assertNotEqual("exact", compile_oracle_card(wrong, **options).status)
                with patch("quorune.native_rules.native.named_dinosaur_self_copy_name", return_value=None):
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_attack_copies_twice_with_its_printed_name_and_retained_trigger(self):
        game = self.session(32190001)
        source = self.add(game.engine, CARD)
        first = self.add(game.engine, "Colossal Dreadmaw", ref="sunfrill-first-dinosaur")
        second = self.add(game.engine, "Ripjaw Raptor", ref="sunfrill-second-dinosaur")
        enemy = self.add(game.engine, "Colossal Dreadmaw", seat="C", ref="sunfrill-opposing-dinosaur")
        assault = self.add(game.engine, "Relentless Assault", zone="hand")
        for index, name in enumerate(("Mountain", "Mountain", "Forest", "Forest")):
            self.add(game.engine, name, ref=f"sunfrill-land-{index}")
        source.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        self.assert_closed(game, assault)
        self.prepare(game)
        self.checkpoint(game)
        identity = source.logical_object_id

        self.attack(game, [(source, "B")])
        game = self.replay(game, load=True)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": [enemy.ref]}).ok)
        self.target(game, "A", [first.ref])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        result = game.act("pilot:A", {"action_id": "choose", "choice": "apply"})
        self.assertTrue(result.ok, result.summary)
        current = game.state.cards[source.object_id]
        self.assertEqual(CARD, game.engine.display_name(current.object_id))
        self.assertEqual(identity, current.logical_object_id)
        self.assertEqual(6, game.engine._numeric_stat(current.object_id, "power"))
        self.assertIn("trample", game.engine._combat_keywords(current))

        self.until(game, lambda current_game: current_game.state.phase == "postcombat_main")
        self.cast_for(game, "A", assault)
        self.resolve_top(game)
        self.attack(game, [(current, "D")])
        self.target(game, "A", [second.ref])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "choose", "choice": "apply"})
        self.assertTrue(result.ok, result.summary)
        current = game.state.cards[source.object_id]
        self.assertEqual((CARD, identity), (game.engine.display_name(current.object_id), current.logical_object_id))
        self.assertEqual(4, game.engine._numeric_stat(current.object_id, "power"))
        self.assertNotIn("trample", game.engine._combat_keywords(current))
        self.replay(game, load=True)
