"""Family D Wave 3: 'This Vehicle' self-subject + 'it's' contraction in
conditional characteristic settings (War Balloon exact + Weatherlight Compleated static).
"""
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.fixed_characteristic_settings import fixed_characteristic_setting_handler
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class FamilyStaticWave3Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-static-w3.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-static-w3-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "Family D Wave 3 fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _assert_fam_static_w3_requires_capability(self, record, capability_id):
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

    def test_fam_static_w3_war_balloon_exact_and_fail_closed(self):
        balloon = self.db.lookup("War Balloon", fuzzy=False)
        ir = compile_oracle_card(
            balloon,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        programs = generated_programs(
            self.db,
            balloon,
            capability_registry=self.registry,
            capability_profile="commander_review",
            trust_level="trusted",
        )
        self.assertEqual(4, len(programs))
        self.assertTrue(all(p.trust_level == "trusted" for p in programs))
        self._assert_fam_static_w3_requires_capability(
            balloon, "continuous.characteristics.fixed_public_setting"
        )
        self._assert_fam_static_w3_requires_capability(
            balloon, "continuous.characteristics.fixed_public_state"
        )

        # Bonus sibling static program: Weatherlight Compleated static ability is trusted
        # (trigger_effect remains residual honestly).
        weatherlight = self.db.lookup("Weatherlight Compleated", fuzzy=False)
        wl_programs = generated_programs(
            self.db,
            weatherlight,
            capability_registry=self.registry,
            capability_profile="commander_review",
            trust_level="trusted",
        )
        wl_eval = next(p for p in wl_programs if p.event == "characteristics.evaluate")
        self.assertEqual("trusted", wl_eval.trust_level)
        self.assertEqual(
            "source_counter_at_least",
            wl_eval.handlers[0]["source_condition"]["kind"],
        )
        self.assertEqual(4, wl_eval.handlers[0]["source_condition"]["amount"])
        self.assertEqual(
            "phyresis",
            wl_eval.handlers[0]["source_condition"]["counter_name"],
        )

    def test_fam_static_w3_negative_guards(self):
        self.assertIsNotNone(
            fixed_characteristic_setting_handler(
                "As long as this Vehicle has three or more fire counters on it, it's an artifact creature.",
                source_name="War Balloon",
            )
        )
        # Non-positive counter threshold fails closed.
        self.assertIsNone(
            fixed_characteristic_setting_handler(
                "As long as this Vehicle has 0 fire counters on it, it's an artifact creature.",
                source_name="War Balloon",
            )
        )
        # Unsupported subtype self-reference fails closed.
        self.assertIsNone(
            fixed_characteristic_setting_handler(
                "As long as this Starship has three or more fire counters on it, it's an artifact creature.",
                source_name="War Balloon",
            )
        )
        # Unsupported modifier body fails closed.
        self.assertIsNone(
            fixed_characteristic_setting_handler(
                "As long as this Vehicle has three or more fire counters on it, it gains control of target permanent.",
                source_name="War Balloon",
            )
        )

    def test_fam_static_w3_war_balloon_live_animation_and_replay(self):
        game = self.session(71630101)
        game.state.config.semantic_policy = "trusted_only"
        balloon = self.add(game.engine, "War Balloon", seat="A", ref="balloon")
        self.assert_closed(game, balloon)
        self.prepare(game, actor="A", active="A", mana={"C": 1})

        def card_types():
            types, subtypes, _ = game.engine._effective_type_parts(
                game.state.cards[balloon.object_id]
            )
            return ({t.casefold() for t in types}, {s.casefold() for s in subtypes})

        # 0 fire counters: Artifact — Vehicle, not a creature.
        types_0, subtypes_0 = card_types()
        self.assertIn("artifact", types_0)
        self.assertNotIn("creature", types_0)
        self.assertIn("vehicle", subtypes_0)

        # 2 fire counters: still not a creature.
        game.state.cards[balloon.object_id].counters["fire"] = 2
        types_2, _ = card_types()
        self.assertNotIn("creature", types_2)

        # Checkpoint at 2 fire counters, then activate "{1}: Put a fire counter on this Vehicle."
        self.prepare(game, actor="A", active="A", mana={"C": 1})
        self.checkpoint(game)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        put_counter = next(
            row for row in actions
            if row.get("action") == "activate"
            and "fire counter" in row.get("label", "").casefold()
        )
        result = game.act("pilot:A", {"action_id": put_counter["id"], "pay": "auto"})
        self.assertTrue(result.ok, result)
        self.resolve(game)

        # 3 fire counters: becomes Artifact Creature — Vehicle with flying!
        self.assertEqual(3, game.state.cards[balloon.object_id].counters.get("fire"))
        types_3, subtypes_3 = card_types()
        self.assertTrue({"artifact", "creature"} <= types_3)
        self.assertIn("vehicle", subtypes_3)
        self.assertIn(
            "flying",
            {k.casefold() for k in game.engine._combat_keywords(game.state.cards[balloon.object_id])},
        )
        self.replay(game, load=True)
