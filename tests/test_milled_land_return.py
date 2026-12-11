from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.native_rules import native
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.milled_land_return import CAPABILITY, PREDICATE, node_dependencies
from scripts.build_test_database import build_fixture_database


class MilledLandReturnTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "milled-land-return.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/milled-land-return-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Committed milled land return", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_native_recognition_requires_both_results_and_the_exact_milled_land_filter(self):
        record = self.db.lookup("Tato Farmer", fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                activation, = (node for node in ir.faces[0].nodes if node.event == "activate")
                self.assertIn(CAPABILITY, activation.capability_dependencies)
                self.assertEqual(PREDICATE, activation.target_schema["predicate"])
                self.assertFalse(node_dependencies(activation.effects, {**activation.target_schema, "owner_relation": "you"}))
                for method in ("is_milled_land_tapped_return_text", "is_optional_two_rad_text"):
                    with patch.object(native, "ScopedCommittedMill", wraps=native.ScopedCommittedMill) as owner:
                        getattr(owner, method).return_value = False
                        self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_actual_foreign_mill_offers_only_the_live_land_and_then_optional_landfall_rad(self):
        game = self.session(37800001)
        source = self.add(game.engine, "Tato Farmer")
        source.acquired_control_turn_count = -1
        mill = self.add(game.engine, "Thought Scour", zone="hand")
        old_land = self.add(game.engine, "Swamp", seat="B", zone="graveyard", ref="tato-not-milled")
        fresh_land = self.add(game.engine, "Island", seat="B", zone="library", ref="tato-milled-land")
        fresh_creature = self.add(game.engine, "Grizzly Bears", seat="B", zone="library", ref="tato-milled-creature")
        self.assert_closed(game, source)
        self.prepare(game, mana={"U": 1})
        self.checkpoint(game)

        self.cast(game, "A", mill, ["B"])
        self.assertIsNone(self.resolve(game))
        self.assertTrue(all(game.state.cards[c.object_id].zone == "graveyard" for c in (fresh_land, fresh_creature)))
        self.priority(game, "A")
        offers = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        ability, = (row for row in offers if row["id"].startswith(f"activate:{source.ref}:"))
        self.assertEqual([fresh_land.ref], ability["target_schema"]["legal_refs"])
        before = authoritative_state_hash(game.state)
        for illegal in (old_land.ref, fresh_creature.ref):
            result = game.act("pilot:A", {"action_id": ability["id"], "targets": [illegal], "pay": "auto"})
            self.assertFalse(result.ok, result.summary)
            self.assertEqual(before, authoritative_state_hash(game.state))

        result = game.act("pilot:A", {"action_id": ability["id"], "targets": [fresh_land.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        choice = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (choice.kind, choice.actors))
        current = game.state.cards[fresh_land.object_id]
        self.assertEqual(("battlefield", "B", "A", True), (current.zone, current.owner, current.controller, current.tapped))

        for accept in (False, True):
            with self.subTest(accept=accept):
                branch = self.replay(game, load=True)
                result = branch.act("pilot:A", {"action_id": "choose", "choice": "put" if accept else "decline"})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(branch))
                self.assertEqual(2 if accept else 0, branch.state.players["A"].counters.get("rad", 0))
                self.assertTrue(all(branch.state.players[seat].counters.get("rad", 0) == 0 for seat in "BCD"))
                self.replay(branch, load=True)
