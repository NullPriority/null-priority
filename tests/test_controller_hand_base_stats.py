"""Measure the hand on resolution and retain only the original creature cohort."""
from quorune.rules.capabilities import read_capability_registry_document

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules import controller_hand_base_stats
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from scripts.build_test_database import build_fixture_database
from scripts.update_capability_evidence import build_index, discover_tests


class ControllerHandBaseStatsTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "controller-hand-base-stats.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "controller-hand-base-stats-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Hand count base stats", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_jolrael_sets_only_current_creatures_to_hand_size_after_a_real_response(self):
        game = self.session(60363239)
        jolrael = self.add(game.engine, "Jolrael, Mwonvuli Recluse")
        own = self.add(game.engine, "Generic Bound Body", ref="jolrael-current-body")
        own.counters["+1/+1"] = 1
        opposing = self.add(game.engine, "Generic Bound Body", seat="B", ref="jolrael-opposing-body")
        later = self.add(game.engine, "Grizzly Bears", zone="hand")
        growth = self.add(game.engine, "Giant Growth", zone="hand")
        self.assert_closed(game, jolrael)
        # The witness measures the known hand left by the two scenario cards.
        for object_id in tuple(game.state.players["A"].zones["hand"]):
            if object_id not in {later.object_id, growth.object_id}:
                game.engine.move_card(object_id, "outside", log=False, semantic_events=False)
        self.prepare(game, mana={"C": 5, "G": 4})
        self.checkpoint(game)

        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        ability, = (row for row in actions if row["id"].startswith(f"activate:{jolrael.ref}:"))
        result = game.act("pilot:A", {"action_id": ability["id"], "pay": "auto", "reserve": {"C": 1, "G": 2}})
        self.assertTrue(result.ok, result.summary)
        self.cast_for(game, "A", growth, [own.ref], reserve={"C": 1, "G": 1})
        self.resolve_top(game)
        self.assertEqual(1, len(game.state.players["A"].zones["hand"]))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(5, game.engine._numeric_stat(own.object_id, "power"))
        self.assertEqual(1, game.engine._numeric_stat(jolrael.object_id, "toughness"))
        self.assertEqual((2, 6), tuple(
            game.engine._numeric_stat(opposing.object_id, stat) for stat in ("power", "toughness")
        ))
        self.assertNotIn(later.ref, json.dumps(game.packet("pilot:B", full=True)))

        self.cast_for(game, "A", later)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(0, len(game.state.players["A"].zones["hand"]))
        self.assertEqual(5, game.engine._numeric_stat(own.object_id, "power"))
        self.assertEqual(2, game.engine._numeric_stat(later.object_id, "power"))
        self.replay(game, load=True)

    def test_jolrael_requires_the_verified_cohort_base_stat_capability(self):
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        owner = next(row for row in raw["capabilities"] if row["id"] == controller_hand_base_stats.CAPABILITY)
        owner.update(status="blocked", blockers=["withheld locked cohort base stats"])
        registry = CapabilityRegistry(raw)
        index = build_index(
            registry_value=raw,
            declaration_source=read_evidence_document(ROOT / "platform/capability-evidence-declarations.json"),
            discovered_test_ids=set(discover_tests(ROOT).values()),
        )
        registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
        record = self.db.lookup("Jolrael, Mwonvuli Recluse")
        program = compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")
        blockers = [item for residual in program.material_residuals for item in residual.blockers]
        self.assertTrue(any("status:" + owner["id"] + ":blocked" in item for item in blockers), blockers)

    def test_jolrael_base_amount_mutation_is_killed(self):
        original = controller_hand_base_stats.hand_base_component
        witness = type(self)("test_jolrael_sets_only_current_creatures_to_hand_size_after_a_real_response")
        result = unittest.TestResult()
        with patch.object(controller_hand_base_stats, "hand_base_component", side_effect=lambda amount: original(amount + 1)):
            witness.run(result)
        self.assertEqual([], result.errors)
        self.assertEqual(1, len(result.failures))
