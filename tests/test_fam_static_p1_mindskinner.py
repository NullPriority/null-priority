"""P1 #57: The Mindskinner — CR 120.4b, 615.5, 615.12, 615.12a, 701.17.
Zero new capabilities; reuses damage.prevention.persistent_amount,
zone.mill.fixed, and zone.change.destination_replacement.
"""
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.replacement.operations import (
    OPPONENTS_DAMAGE_MILL_VERSION,
    PreventAmount,
    ReplacementOperationError,
    operation_from_dict,
)
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.semantic_runtime.damage_replacements import (
    OpponentsMillPreventionHandler,
    opponents_mill_prevention_descriptor,
)
from scripts.build_test_database import build_fixture_database


class FamilyStaticP1MindskinnerTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-static-p1-mindskinner.sqlite3"
        build_fixture_database(
            [ROOT / "tests/fixtures/fam-static-p1-mindskinner.json"], path
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "Family D P1 Mindskinner fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _assert_mindskinner_requires_capability(self, record, capability_id):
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

    def test_fam_static_p1_mindskinner_exact_trusted_and_fail_closed(self):
        record = self.db.lookup("The Mindskinner", fuzzy=False)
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
            "damage.prevention.persistent_amount",
            "zone.mill.fixed",
            "zone.change.destination_replacement",
        ):
            self._assert_mindskinner_requires_capability(record, cap)

    def test_fam_static_p1_mindskinner_negative_operation_and_descriptor_mutants(self):
        op = PreventAmount(
            schema_version=OPPONENTS_DAMAGE_MILL_VERSION, mill_opponents_of="A"
        )
        self.assertTrue(op.tracks_unpreventable_amount)
        payload = op.to_dict()
        self.assertEqual(
            {"op": "prevent", "schema_version": OPPONENTS_DAMAGE_MILL_VERSION, "mill_opponents_of": "A"},
            payload,
        )
        self.assertEqual(op, operation_from_dict(payload))

        for kwargs in (
            {"schema_version": OPPONENTS_DAMAGE_MILL_VERSION, "mill_opponents_of": ""},
            {"schema_version": OPPONENTS_DAMAGE_MILL_VERSION, "mill_opponents_of": "$controller"},
            {"schema_version": OPPONENTS_DAMAGE_MILL_VERSION, "mill_opponents_of": "A", "amount": 3},
            {"schema_version": OPPONENTS_DAMAGE_MILL_VERSION, "mill_opponents_of": "A", "mill_player": "A"},
            {"schema_version": 9, "mill_opponents_of": "A"},
        ):
            with self.assertRaises(ReplacementOperationError):
                PreventAmount(**kwargs)

        handler = OpponentsMillPreventionHandler()
        base = opponents_mill_prevention_descriptor()
        handler.validate(base)
        for mutate in (
            lambda d: d["condition"]["scopes"][0]["scope"].update(source_controller_relation="any"),
            lambda d: d["condition"]["scopes"][0]["scope"].update(target_controller_relation="source_controller"),
            lambda d: d["condition"]["scopes"][0]["scope"].update(target_kinds=["permanent"]),
            lambda d: d["modification"].update(amount=3),
        ):
            bad = deepcopy(base)
            mutate(bad)
            with self.assertRaises(ValueError):
                handler.validate(bad)

    def test_fam_static_p1_mindskinner_live_multiplayer_prevention_mill_and_replay(self):
        game = self.session(71650101)
        game.state.config.semantic_policy = "trusted_only"
        mindskinner = self.add(
            game.engine, "The Mindskinner", seat="A", ref="mindskinner"
        )
        self.assert_closed(game, mindskinner)
        bolt = self.add(game.engine, "Lightning Bolt", seat="A", ref="bolt", zone="hand")
        self.assert_closed(game, bolt)
        self.prepare(game, actor="A", active="A", mana={"R": 1})
        self.checkpoint(game)

        active_seats = list(game.engine.active_seats)
        opponents = [s for s in active_seats if s != "A"]
        self.assertGreaterEqual(len(opponents), 1)
        life_before = {s: game.state.players[s].life for s in active_seats}
        lib_before = {
            s: sum(1 for c in game.state.cards.values() if c.owner == s and c.zone == "library")
            for s in active_seats
        }
        gy_before = {
            s: sum(1 for c in game.state.cards.values() if c.owner == s and c.zone == "graveyard")
            for s in active_seats
        }

        target_opp = opponents[0]
        self.cast_for(game, "A", bolt, [target_opp])
        self.resolve(game)

        # Damage prevented: target opponent loses 0 life!
        self.assertEqual(life_before[target_opp], game.state.players[target_opp].life)
        # EVERY opponent mills 3 cards simultaneously; controller A does NOT mill!
        for opp in opponents:
            lib_after = sum(1 for c in game.state.cards.values() if c.owner == opp and c.zone == "library")
            gy_after = sum(1 for c in game.state.cards.values() if c.owner == opp and c.zone == "graveyard")
            self.assertEqual(lib_before[opp] - 3, lib_after, f"opponent {opp} library")
            self.assertEqual(gy_before[opp] + 3, gy_after, f"opponent {opp} graveyard")
        lib_a_after = sum(1 for c in game.state.cards.values() if c.owner == "A" and c.zone == "library")
        self.assertEqual(lib_before["A"], lib_a_after)

        self.replay(game, load=True)

    def test_fam_static_p1_mindskinner_negative_scopes_and_replay(self):
        # 1) Own source dealing damage to YOURSELF is NOT prevented and mills nobody.
        game1 = self.session(71650202)
        game1.state.config.semantic_policy = "trusted_only"
        self.add(game1.engine, "The Mindskinner", seat="A", ref="ms1")
        bolt1 = self.add(game1.engine, "Lightning Bolt", seat="A", ref="bolt1", zone="hand")
        self.prepare(game1, actor="A", active="A", mana={"R": 1})
        self.checkpoint(game1)
        life_a = game1.state.players["A"].life
        libs_before = {
            s: sum(1 for c in game1.state.cards.values() if c.owner == s and c.zone == "library")
            for s in game1.engine.active_seats
        }
        self.cast_for(game1, "A", bolt1, ["A"])
        self.resolve(game1)
        self.assertEqual(life_a - 3, game1.state.players["A"].life)
        for s in game1.engine.active_seats:
            self.assertEqual(
                libs_before[s],
                sum(1 for c in game1.state.cards.values() if c.owner == s and c.zone == "library"),
            )
        self.replay(game1, load=True)

        # 2) Own source dealing damage to a CREATURE is NOT prevented and mills nobody.
        game2 = self.session(71650203)
        game2.state.config.semantic_policy = "trusted_only"
        self.add(game2.engine, "The Mindskinner", seat="A", ref="ms2")
        bears = self.add(game2.engine, "Grizzly Bears", seat="B", ref="bears")
        bolt2 = self.add(game2.engine, "Lightning Bolt", seat="A", ref="bolt2", zone="hand")
        self.prepare(game2, actor="A", active="A", mana={"R": 1})
        self.checkpoint(game2)
        libs_before2 = {
            s: sum(1 for c in game2.state.cards.values() if c.owner == s and c.zone == "library")
            for s in game2.engine.active_seats
        }
        self.cast_for(game2, "A", bolt2, [bears.ref])
        self.resolve(game2)
        self.assertEqual("graveyard", game2.state.cards[bears.object_id].zone)
        for s in game2.engine.active_seats:
            self.assertEqual(
                libs_before2[s],
                sum(1 for c in game2.state.cards.values() if c.owner == s and c.zone == "library"),
            )
        self.replay(game2, load=True)

        # 3) Opponent's source dealing damage to another opponent is NOT prevented.
        game3 = self.session(71650204)
        game3.state.config.semantic_policy = "trusted_only"
        self.add(game3.engine, "The Mindskinner", seat="A", ref="ms3")
        shock = self.add(game3.engine, "Shock", seat="B", ref="shock", zone="hand")
        self.prepare(game3, actor="B", active="B", mana={"R": 1})
        self.checkpoint(game3)
        other_opp = next(s for s in game3.engine.active_seats if s not in {"A", "B"})
        life_other = game3.state.players[other_opp].life
        libs_before3 = {
            s: sum(1 for c in game3.state.cards.values() if c.owner == s and c.zone == "library")
            for s in game3.engine.active_seats
        }
        self.cast_for(game3, "B", shock, [other_opp])
        self.resolve(game3)
        self.assertEqual(life_other - 2, game3.state.players[other_opp].life)
        for s in game3.engine.active_seats:
            self.assertEqual(
                libs_before3[s],
                sum(1 for c in game3.state.cards.values() if c.owner == s and c.zone == "library"),
            )
        self.replay(game3, load=True)
