"""P1 unlock owner tests for Monk Gyatso (optional event-bound airbend)."""
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import mock
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.airbend import CAST_CAPABILITY, airbend_cast_option
from quorune.rules.airbend_target_announcement import (
    TARGET_ANNOUNCEMENT_AIRBEND_CAPABILITY,
    another_controlled_creature_target_condition,
    target_announcement_airbend_dependencies,
    target_announcement_airbend_program_dependencies,
    target_announcement_optional_airbend_effect,
)
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.target_announcements import TARGET_ANNOUNCEMENT_EVENT
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database


def _extended_registry(base: CapabilityRegistry, *, demote: str | None = None) -> CapabilityRegistry:
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    if demote is not None:
        for entry in raw["capabilities"]:
            if entry["id"] == demote:
                entry["status"] = "implemented"
    tpl = next(c for c in raw["capabilities"] if c["id"] == "keyword_action.airbend_creature_set")
    raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] != TARGET_ANNOUNCEMENT_AIRBEND_CAPABILITY]
    raw["capabilities"].append({
        **tpl,
        "id": TARGET_ANNOUNCEMENT_AIRBEND_CAPABILITY,
        "status": "implemented" if demote == TARGET_ANNOUNCEMENT_AIRBEND_CAPABILITY else "trusted",
        "applicability": {
            "summary": "Optionally airbend the originally targeted other controlled creature on target announcement.",
            "inputs": ["normalized target announcement event", "other controlled creature", "optional controller choice"],
            "outputs": ["optional exile with airbend {2} cast permission", "exact replay"],
            "exclusions": ["self targeting", "opponent creatures", "mandatory airbend", "targeted triggers"],
        },
    })
    extended = CapabilityRegistry(raw)
    extended.mark_evidence_verified(base.evidence_fingerprint)
    return extended


class FamP1MonkGyatsoTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-p1-monk-gyatso.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-p1-monk-gyatso.json"], path)
        cls.db = CardDatabase(path)
        cls.default_registry = load_default_capability_registry()
        cls.extended_registry = _extended_registry(cls.default_registry)
        cls.registry = cls.extended_registry
        cls.semantics = SemanticRegistry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "FAM P1 Monk Gyatso fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _extended_session(self, seed: int):
        game = self.session(seed)
        game.engine.capabilities = self.extended_registry
        game.state.config.semantic_policy = "trusted_only"
        for name in ("Monk Gyatso", "Giant Growth"):
            rec = self.db.lookup(name, fuzzy=False)
            for program in generated_programs(
                self.db,
                rec,
                capability_registry=self.extended_registry,
                capability_profile="commander_duel",
                trust_level="trusted",
            ):
                game.engine.semantics.put(program)
        return game

    def test_fam_p1_monk_gyatso_fails_closed_under_default_registry(self):
        rec = self.db.lookup("Monk Gyatso", fuzzy=False)
        default_ir = compile_oracle_card(
            rec, capability_registry=self.default_registry, capability_profile="commander_duel",
        )
        self.assertEqual("exact", default_ir.status, default_ir.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] != TARGET_ANNOUNCEMENT_AIRBEND_CAPABILITY]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(self.default_registry.evidence_fingerprint)
        ir = compile_oracle_card(
            rec, capability_registry=stripped, capability_profile="commander_duel",
        )
        self.assertNotEqual("exact", ir.status)
        blockers = {b for r in ir.material_residuals for b in r.blockers}
        self.assertIn(f"capability:missing:{TARGET_ANNOUNCEMENT_AIRBEND_CAPABILITY}", blockers)

    def test_fam_p1_monk_gyatso_compiles_exact_under_extended_registry_and_demotes(self):
        rec = self.db.lookup("Monk Gyatso", fuzzy=False)
        ir = compile_oracle_card(
            rec, capability_registry=self.extended_registry, capability_profile="commander_duel",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        compiled = compile_best_available_card_program(
            self.db, rec, semantic_registry=self.semantics,
            capability_registry=self.extended_registry, capability_profile="commander_duel",
        )
        binding = bind_card_program_runtime(
            compiled, capability_registry=self.extended_registry, profile="commander_duel",
        )
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertEqual([], binding["blockers"])

        for cid in (TARGET_ANNOUNCEMENT_AIRBEND_CAPABILITY, CAST_CAPABILITY):
            with self.subTest(demoted=cid):
                demoted = _extended_registry(self.default_registry, demote=cid)
                demoted_ir = compile_oracle_card(
                    rec, capability_registry=demoted, capability_profile="commander_duel",
                )
                self.assertNotEqual("exact", demoted_ir.status)

    def test_fam_p1_monk_gyatso_negative_guards(self):
        good_effect = target_announcement_optional_airbend_effect()
        self.assertEqual((), target_announcement_airbend_dependencies((good_effect,), {"count": 1}))
        base = {
            "effects": (good_effect,),
            "target_schema": None,
            "event": TARGET_ANNOUNCEMENT_EVENT,
            "active_zone": "battlefield",
            "cost_schema": None,
            "handlers": (),
            "event_condition": another_controlled_creature_target_condition(),
        }
        self.assertTrue(target_announcement_airbend_program_dependencies(SimpleNamespace(**base)))
        for overrides in (
            {"event": "permanent.enter.self"},
            {"active_zone": "hand"},
            {"target_schema": {"count": 1}},
            {"event_condition": {"field": "controller", "op": "eq", "value": "$source.controller"}},
        ):
            with self.assertRaises(ValueError):
                target_announcement_airbend_program_dependencies(SimpleNamespace(**{**base, **overrides}))

    def test_fam_p1_monk_gyatso_ignores_self_and_opponent_creature(self):
        game = self._extended_session(71400701)
        gyatso = self.add(game.engine, "Monk Gyatso", seat="A", ref="gyatso")
        opp_bears = self.add(game.engine, "Grizzly Bears", seat="B", ref="opp-bears")
        gg1 = self.add(game.engine, "Giant Growth", seat="A", zone="hand", ref="gg1")
        gg2 = self.add(game.engine, "Giant Growth", seat="A", zone="hand", ref="gg2")
        self.prepare(game, actor="A", active="A", mana={"G": 2, "C": 2})
        self.checkpoint(game)

        # Targeting Monk Gyatso itself -> no trigger.
        res1 = game.act("pilot:A", {"action_id": f"cast:{gg1.ref}", "targets": [gyatso.ref], "pay": "auto"})
        self.assertTrue(res1.ok, res1.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[gyatso.object_id].zone)

        # Targeting opponent's creature -> no trigger.
        res2 = game.act("pilot:A", {"action_id": f"cast:{gg2.ref}", "targets": [opp_bears.ref], "pay": "auto"})
        self.assertTrue(res2.ok, res2.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[opp_bears.object_id].zone)

    def test_fam_p1_monk_gyatso_airbends_other_controlled_creature_decline_and_recast_for_two(self):
        game = self._extended_session(71400702)
        self.add(game.engine, "Monk Gyatso", seat="A", ref="gyatso")
        bears = self.add(game.engine, "Grizzly Bears", seat="A", ref="bears")
        gg1 = self.add(game.engine, "Giant Growth", seat="A", zone="hand", ref="gg1")
        gg2 = self.add(game.engine, "Giant Growth", seat="A", zone="hand", ref="gg2")
        self.prepare(game, actor="A", active="A", mana={"G": 2, "C": 2})
        self.checkpoint(game)

        # Cast Giant Growth on own other creature -> optional airbend -> decline!
        res1 = game.act("pilot:A", {"action_id": f"cast:{gg1.ref}", "targets": [bears.ref], "pay": "auto"})
        self.assertTrue(res1.ok, res1.summary)
        pending = self.resolve(game)
        self.assertIsNotNone(pending)
        self.assertEqual("semantic.choice", pending.kind)
        dec = game.act("pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertTrue(dec.ok, dec.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[bears.object_id].zone)

        # Cast second Giant Growth on own other creature -> optional airbend -> apply!
        res2 = game.act("pilot:A", {"action_id": f"cast:{gg2.ref}", "targets": [bears.ref], "pay": "auto"})
        self.assertTrue(res2.ok, res2.summary)
        pending2 = self.resolve(game)
        self.assertIsNotNone(pending2)
        self.assertEqual("semantic.choice", pending2.kind)
        app = game.act("pilot:A", {"action_id": "choose", "choice": "apply"})
        self.assertTrue(app.ok, app.summary)
        self.assertIsNone(self.resolve(game))
        exiled_bears = game.state.cards[bears.object_id]
        self.assertEqual("exile", exiled_bears.zone)
        self.assertIsNotNone(airbend_cast_option(exiled_bears, "A"))

        with mock.patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.extended_registry):
            game = self.replay(game, load=True)

        # Recast Grizzly Bears from exile for {2} via airbend alternate cost!
        recast = game.act(
            "pilot:A",
            {"action_id": f"cast:{bears.ref}", "cost_option": "airbend", "pay": "auto"},
        )
        self.assertTrue(recast.ok, recast.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[bears.object_id].zone)
        self.assertEqual(0, game.state.players["A"].mana_pool.get("C", 0))

        with mock.patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.extended_registry):
            self.replay(game, load=True)
