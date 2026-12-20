"""P1 #172: Tavern Brawler — commander-granted upkeep exile, +X/+0 pump from
exiled card's mana value (CR 202.3), and temporary play permission this turn.
Zero new capabilities.
"""
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.impulse_access_model import (
    IMPULSE_EXILE_SOURCE_POWER_VERSION,
    impulse_exile_source_power_effect,
    validate_impulse_exile_source_power,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class FamilyStaticP1TavernBrawlerTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-static-p1-tavern-brawler.sqlite3"
        build_fixture_database(
            [ROOT / "tests/fixtures/fam-static-p1-tavern-brawler.json"], path
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "Family D P1 Tavern Brawler fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _assert_tavern_brawler_requires_capability(self, record, capability_id):
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for entry in raw["capabilities"]:
            if entry["id"] == capability_id:
                entry["status"] = "implemented"
        demoted = CapabilityRegistry(raw)
        demoted.mark_evidence_verified(self.registry.evidence_fingerprint)
        ir = compile_oracle_card(
            record,
            capability_registry=demoted,
            capability_profile="commander_review",
        )
        self.assertNotEqual(
            "exact",
            ir.status,
            f"{record.name} should fail closed without {capability_id}",
        )
        self.assertTrue(ir.material_residuals)

    def test_fam_static_p1_tavern_brawler_exact_trusted_and_fail_closed(self):
        record = self.db.lookup("Tavern Brawler", fuzzy=False)
        ir = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        programs = generated_programs(
            self.db,
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
            trust_level="trusted",
        )
        self.assertEqual(2, len(programs))
        self.assertTrue(all(p.trust_level == "trusted" for p in programs))
        for cap in (
            "zone.impulse_access.fixed",
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "state_query.commander.designation",
            "continuous.ability.fixed_query_grant",
        ):
            self._assert_tavern_brawler_requires_capability(record, cap)

    def test_fam_static_p1_tavern_brawler_negative_effect_guards(self):
        eff = impulse_exile_source_power_effect()
        validate_impulse_exile_source_power(eff)
        self.assertEqual(IMPULSE_EXILE_SOURCE_POWER_VERSION, eff["schema_version"])
        for bad in (
            {**eff, "count": 2},
            {**eff, "duration": "until_next_end_step"},
            {**eff, "schema_version": 1},
            {**eff, "extra": True},
        ):
            with self.assertRaises(ValueError):
                validate_impulse_exile_source_power(bad)

    def test_fam_static_p1_tavern_brawler_live_upkeep_exile_pump_and_replay(self):
        game = self.session(71660101)
        game.state.config.semantic_policy = "trusted_only"
        brawler = self.add(game.engine, "Tavern Brawler", seat="A", ref="brawler")
        self.assert_closed(game, brawler)
        # Move A's real commander Isamaru (2/2) onto the battlefield.
        isamaru = next(
            c for c in game.state.cards.values() if c.is_commander and c.owner == "A"
        )
        game.engine.move_card(isamaru.object_id, "battlefield", controller="A", log=False)
        # Non-commander creature must NOT receive the granted upkeep trigger.
        self.add(game.engine, "Grizzly Bears", seat="A", ref="bears")
        # Stack top of A's library with Shivan Dragon (MV 6).
        dragon = self.add(game.engine, "Shivan Dragon", seat="A", ref="dragon", zone="library")
        lib_a = game.state.players["A"].zones["library"]
        lib_a[:] = [c for c in lib_a if c != dragon.object_id] + [dragon.object_id]

        # Enter A's upkeep step cleanly and trigger granted abilities.
        e = game.engine
        e.permissions.invalidate_current()
        e.state.pending_decision = None
        e.state.priority_player = None
        e.state.priority_passes = []
        e._enter_step(phase="beginning", step="upkeep", active="A")
        self.assertEqual(1, len(game.state.stack), "Only commander Isamaru should trigger")
        self.assertEqual(isamaru.object_id, game.state.stack[0].source_object_id)
        e._issue_priority("A")
        self.checkpoint(game)
        self.resolve(game)

        # Shivan Dragon is exiled with temporary play permission this turn.
        exiled_dragon = game.state.cards[dragon.object_id]
        self.assertEqual("exile", exiled_dragon.zone)
        self.assertIn("temporary_play_permission", exiled_dragon.annotations)
        # Isamaru (2/2) gets +6/+0 until end of turn -> 8/2!
        data = game.engine._effective_card_data(game.state.cards[isamaru.object_id])
        self.assertEqual(("8", "2"), (str(data.get("power")), str(data.get("toughness"))))
        self.replay(game, load=True)

    def test_fam_static_p1_tavern_brawler_land_gives_zero_pump_still_playable(self):
        game = self.session(71660202)
        game.state.config.semantic_policy = "trusted_only"
        brawler2 = self.add(game.engine, "Tavern Brawler", seat="A", ref="brawler2")
        self.assert_closed(game, brawler2)
        isamaru = next(
            c for c in game.state.cards.values() if c.is_commander and c.owner == "A"
        )
        game.engine.move_card(isamaru.object_id, "battlefield", controller="A", log=False)
        plains = self.add(game.engine, "Plains", seat="A", ref="plains-top", zone="library")
        lib_a = game.state.players["A"].zones["library"]
        lib_a[:] = [c for c in lib_a if c != plains.object_id] + [plains.object_id]

        e = game.engine
        e.permissions.invalidate_current()
        e.state.pending_decision = None
        e.state.priority_player = None
        e.state.priority_passes = []
        e._enter_step(phase="beginning", step="upkeep", active="A")
        self.assertEqual(1, len(game.state.stack))
        self.assertEqual(isamaru.object_id, game.state.stack[0].source_object_id)
        e._issue_priority("A")
        self.checkpoint(game)
        self.resolve(game)

        exiled_land = game.state.cards[plains.object_id]
        self.assertEqual("exile", exiled_land.zone)
        self.assertIn("temporary_play_permission", exiled_land.annotations)
        # Land has mana value 0 -> Isamaru stays 2/2.
        data = game.engine._effective_card_data(game.state.cards[isamaru.object_id])
        self.assertEqual(("2", "2"), (str(data.get("power")), str(data.get("toughness"))))
        self.replay(game, load=True)
