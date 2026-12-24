"""Wave 4 unlock for fam_tail_other: Oath of Eorl (Saga chapter III: indestructible counter + monarch)."""
import scenario_protocol_fixture as scenario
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
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.target_set_result_sequences import target_set_result_sequence_capabilities
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown


class FamTailWave4Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-tail-wave4.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-tail-wave4.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "fam-tail-wave4 fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 15), DeckEntry("Mountain", 15)],
            [commander],
        )

    tearDownClass = native_database_teardown()

    def _demoted_registry(self, capability_id):
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for entry in raw["capabilities"]:
            if entry["id"] == capability_id:
                entry["status"] = "implemented"
        demoted = CapabilityRegistry(raw)
        demoted.mark_evidence_verified(self.registry.evidence_fingerprint)
        return demoted

    def test_fam_tail_oath_of_eorl_compiles_exact_trusted_and_fail_closed(self):
        record = self.db.lookup("Oath of Eorl", fuzzy=False)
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
        self.assertEqual(3, len(programs))
        self.assertTrue(all(p.trust_level == "trusted" for p in programs))
        for cap in ("variant.monarch.designate", "permanent.indestructible.ordinary", "resolution.target_set.ordered_results"):
            demoted = self._demoted_registry(cap)
            demoted_ir = compile_oracle_card(
                record,
                capability_registry=demoted,
                capability_profile="commander_review",
            )
            self.assertNotEqual("exact", demoted_ir.status, f"should fail closed without {cap}")
            self.assertTrue(demoted_ir.material_residuals)

    def test_fam_tail_oath_of_eorl_negative_shape_guards(self):
        eff_counter = {
            "counter": "indestructible", "amount": 1, "source": "$source",
            "op": "place_counters_on_targets", "schema_version": 2,
            "cards": "$targets", "maximum_targets": 1,
        }
        eff_monarch = {"op": "become_monarch", "player": "$controller"}
        mechs = {"cr-122-counters", "cr-115-targets", "indestructible", "quantified-counter-target-set", "cr-725-the-monarch", "shared-target-set-result-sequence"}
        # Negative: missing up_to: 1 is rejected.
        self.assertEqual(
            (),
            target_set_result_sequence_capabilities(
                effects=(eff_counter, eff_monarch),
                target_schema={"zones": ["battlefield"], "categories": ["permanent"], "subtypes_any": ["human"], "count": 1},
                mechanic_ids=mechs,
            ),
        )
        # Negative: wrong monarch player binding is rejected.
        self.assertEqual(
            (),
            target_set_result_sequence_capabilities(
                effects=(eff_counter, {"op": "become_monarch", "player": "$opponent"}),
                target_schema={"zones": ["battlefield"], "categories": ["permanent"], "subtypes_any": ["human"], "up_to": 1},
                mechanic_ids=mechs,
            ),
        )

    def _trigger_chapter_3(self, game, oath):
        from quorune.saga_progression import capture_saga_lore_turn_action, commit_saga_lore_turn_action

        oath.counters["lore"] = 2
        action = capture_saga_lore_turn_action(game.engine, "A")
        commit_saga_lore_turn_action(game.engine, action)
        game.state.pending_decision = None
        game.engine.pump()
        self.checkpoint(game)

    def test_fam_tail_oath_of_eorl_chapter_3_with_target_and_without_target_and_replay(self):
        # Positive: target a Human token -> gets indestructible counter AND A becomes monarch.
        g1 = self.session(71300401)
        g1.state.config.semantic_policy = "trusted_only"
        oath = self.add(g1.engine, "Oath of Eorl", seat="A", ref="oath")
        self.assert_closed(g1, oath)
        human_ref = g1.engine.create_token(
            "A", name="Human Soldier Token",
            characteristics={"type_line": "Token Creature — Human Soldier", "colors": ["W"], "power": "1", "toughness": "1"},
            reason="Oath of Eorl witness",
        )[0]
        human = next(c for c in g1.state.cards.values() if c.ref == human_ref)
        nonhuman = self.add(g1.engine, "Savannah Lions", seat="A", ref="lion")
        self._trigger_chapter_3(g1, oath)
        prompt = None
        for _ in range(20):
            dec = g1.state.pending_decision
            if dec is None:
                g1.engine.pump()
                continue
            if dec.kind in ("semantic.target", "semantic.choice"):
                prompt = dec
                break
            g1.act(f"pilot:{dec.actors[0]}", {"action_id": "pass"})
        self.assertIsNotNone(prompt)
        # Negative: targeting a non-Human Cat is rejected.
        bad = g1.act("pilot:A", {"action_id": "choose", "targets": [nonhuman.ref]})
        self.assertFalse(bad.ok)
        # Positive: targeting Human token places indestructible counter and grants monarch.
        ok = scenario.accepted_action(self, g1.act, "pilot:A", {"action_id": "choose", "targets": [human.ref]})
        self.assertIsNone(self.resolve(g1))
        self.assertEqual(1, g1.state.cards[human.object_id].counters.get("indestructible", 0))
        self.assertEqual("A", g1.state.monarch)
        self.replay(g1, load=True)

        # Positive: 0 targets chosen (up to one) -> still becomes monarch.
        g2 = self.session(71300402)
        g2.state.config.semantic_policy = "trusted_only"
        oath2 = self.add(g2.engine, "Oath of Eorl", seat="A", ref="oath2")
        self._trigger_chapter_3(g2, oath2)
        prompt2 = None
        for _ in range(20):
            dec = g2.state.pending_decision
            if dec is None:
                g2.engine.pump()
                continue
            if dec.kind in ("semantic.target", "semantic.choice"):
                prompt2 = dec
                break
            g2.act(f"pilot:{dec.actors[0]}", {"action_id": "pass"})
        if prompt2 is not None:
            ok2 = scenario.accepted_action(self, g2.act, "pilot:A", {"action_id": "choose", "targets": []})
        self.assertIsNone(self.resolve(g2))
        self.assertEqual("A", g2.state.monarch)
        self.replay(g2, load=True)
