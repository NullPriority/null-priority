"""P1 slice W18 Wave 2: Ao, the Dawn Sky Mode 2 (creature-or-Vehicle +1/+1 counter set)."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.counter_placement_sets import controlled_creature_or_vehicle_subjects
from quorune.deck import DeckDefinition, DeckEntry
from quorune.object_query import object_matches_query
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


MODE_2_TEXT = "Put two +1/+1 counters on each permanent you control that's a creature or Vehicle."


class AoCreatureOrVehicleCounterTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "p1-res3p-ao.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/p1-res3p-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "P1 W18 Ao Mode 2 fixture",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def test_mode_2_compiles_exact_and_trusted_with_existing_capabilities(self):
        base = self.db.lookup("Nightmare Unmaking", fuzzy=False)
        rec = replace(base, oracle_text=MODE_2_TEXT)
        ir = compile_oracle_card(
            rec, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        progs = generated_programs(
            self.db, rec, capability_registry=self.registry, capability_profile="commander_review",
            trust_level="trusted",
        )
        self.assertEqual(1, len(progs))
        self.assertEqual("trusted", progs[0].trust_level)
        self.assertEqual(
            {"counter.producer.fixed_permanent_set_effect", "state_query.permanent.receiver_union"},
            set(progs[0].capability_dependencies),
        )

    def test_subject_query_matches_creatures_and_uncrewed_vehicles_only(self):
        spec = controlled_creature_or_vehicle_subjects()
        game = self.session(18380001)
        creature = self.add(game.engine, "Grizzly Bears", seat="A")
        vehicle = self.add(game.engine, "Smuggler's Copter", seat="A")
        artifact = self.add(game.engine, "Sol Ring", seat="A")
        opp_creature = self.add(game.engine, "Centaur Courser", seat="B")

        rows = {row.object_id: row for row in game.engine.public_zone_move_object_rows("A")}
        self.assertTrue(object_matches_query(rows[creature.object_id], spec.query))
        self.assertTrue(object_matches_query(rows[vehicle.object_id], spec.query))
        self.assertFalse(object_matches_query(rows[artifact.object_id], spec.query))
        # Controller relation filters out opponent permanents during selection.
        from quorune.affected_permanents import select_affected_permanents

        selected = select_affected_permanents(
            tuple(rows.values()), spec, actor="A", active_seats=("A", "B", "C", "D"),
            apnap_order=("A", "B", "C", "D"),
        )
        selected_ids = {row.object_id for row in selected}
        self.assertEqual({creature.object_id, vehicle.object_id}, selected_ids)
        self.assertNotIn(opp_creature.object_id, selected_ids)
        self.assertNotIn(artifact.object_id, selected_ids)
