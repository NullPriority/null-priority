"""P1 unlock owner tests for The Legend of Yangchen // Avatar Yangchen."""
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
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
from quorune.rules.airbend import airbend_cast_option
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.legend_of_yangchen import (
    AIRBEND_OTHER_NONLAND_CAPABILITY,
    YANGCHEN_CH1_CAPABILITY,
    YANGCHEN_CH2_CAPABILITY,
    airbend_other_nonland_dependencies,
    airbend_other_nonland_effect,
    airbend_other_nonland_schema,
    yangchen_ch1_dependencies,
    yangchen_ch1_effect,
    yangchen_ch2_dependencies,
    yangchen_ch2_effect,
    yangchen_ch2_target_schema,
)
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database


def _extended_registry(base: CapabilityRegistry, *, demote: str | None = None) -> CapabilityRegistry:
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    if demote is not None:
        for entry in raw["capabilities"]:
            if entry["id"] == demote:
                entry["status"] = "implemented"
    tpl_e = next(c for c in raw["capabilities"] if c["id"] == "permanent.exile.effect")
    tpl_d = next(c for c in raw["capabilities"] if c["id"] == "zone.draw.library_to_hand")
    tpl_a = next(c for c in raw["capabilities"] if c["id"] == "keyword_action.airbend_creature_set")
    y_ids = {YANGCHEN_CH1_CAPABILITY, YANGCHEN_CH2_CAPABILITY, AIRBEND_OTHER_NONLAND_CAPABILITY}
    raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] not in y_ids]
    raw["capabilities"].extend([
        {
            **tpl_e,
            "id": YANGCHEN_CH1_CAPABILITY,
            "status": "implemented" if demote == YANGCHEN_CH1_CAPABILITY else "trusted",
            "applicability": {
                "summary": "Starting with controller, each player chooses up to one MV>=3 permanent controlled by controller's opponents; exile them.",
                "inputs": ["APNAP player order", "battlefield permanents with MV>=3 controlled by opponents"],
                "outputs": ["simultaneous exile of chosen permanents", "exact replay"],
                "exclusions": ["controller's own permanents", "MV<3 permanents"],
            },
        },
        {
            **tpl_d,
            "id": YANGCHEN_CH2_CAPABILITY,
            "status": "implemented" if demote == YANGCHEN_CH2_CAPABILITY else "trusted",
            "applicability": {
                "summary": "Optionally have target opponent draw three cards; if you do, draw three cards.",
                "inputs": ["single target opponent", "optional controller choice"],
                "outputs": ["paired 3-card private draws", "exact replay"],
                "exclusions": ["self-targeted opponent slot", "partial draw"],
            },
        },
        {
            **tpl_a,
            "id": AIRBEND_OTHER_NONLAND_CAPABILITY,
            "status": "implemented" if demote == AIRBEND_OTHER_NONLAND_CAPABILITY else "trusted",
            "applicability": {
                "summary": "On controller's second spell each turn, airbend up to one other target nonland permanent.",
                "inputs": ["second spell cast trigger", "up to one other nonland permanent target"],
                "outputs": ["airbend exile with {2} cast permission", "exact replay"],
                "exclusions": ["lands", "self-targeting", "first or third spell"],
            },
        },
    ])
    extended = CapabilityRegistry(raw)
    extended.mark_evidence_verified(base.evidence_fingerprint)
    return extended


class FamP1LegendOfYangchenTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-p1-legend-of-yangchen.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-p1-legend-of-yangchen.json"], path)
        cls.db = CardDatabase(path)
        cls.default_registry = load_default_capability_registry()
        cls.extended_registry = _extended_registry(cls.default_registry)
        cls.registry = cls.extended_registry
        cls.semantics = SemanticRegistry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "FAM P1 The Legend of Yangchen fixture",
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
        for name in ("The Legend of Yangchen // Avatar Yangchen", "Opt"):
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

    def _advance_to_player_choice(self, game):
        commands = {
            "priority": {"action_id": "pass"},
            "combat.attackers": {"action_id": "attack", "attackers": {}},
            "combat.blockers": {"action_id": "block", "blocks": {}},
        }
        for _ in range(600):
            pending = game.state.pending_decision
            if pending is not None and pending.kind in ("semantic.choice", "semantic.target"):
                return pending
            principal = game.pending_principals()[0]
            if pending.kind == "cleanup.discard":
                ctx = game.packet(principal, full=True)["decision"]["ctx"]
                cards = [row["id"] for row in ctx["hand"] if row["id"] not in ("opt1", "opt2")][:ctx["count"]]
                res = game.act(principal, {"action_id": "discard", "cards": cards})
                self.assertTrue(res.ok, res.summary)
                continue
            self.assertIn(pending.kind, commands)
            res = game.act(principal, commands[pending.kind])
            self.assertTrue(res.ok, res.summary)
        self.fail("Expected Saga choice did not arrive")

    def test_fam_p1_legend_of_yangchen_fails_closed_under_default_registry(self):
        rec = self.db.lookup("The Legend of Yangchen // Avatar Yangchen", fuzzy=False)
        default_ir = compile_oracle_card(
            rec, capability_registry=self.default_registry, capability_profile="commander_duel",
        )
        self.assertEqual("exact", default_ir.status, default_ir.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        y_ids = {YANGCHEN_CH1_CAPABILITY, YANGCHEN_CH2_CAPABILITY, AIRBEND_OTHER_NONLAND_CAPABILITY}
        raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] not in y_ids]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(self.default_registry.evidence_fingerprint)
        ir = compile_oracle_card(
            rec, capability_registry=stripped, capability_profile="commander_duel",
        )
        self.assertNotEqual("exact", ir.status)
        self.assertEqual(3, len(ir.material_residuals))

    def test_fam_p1_legend_of_yangchen_compiles_exact_under_extended_registry_and_demotes(self):
        rec = self.db.lookup("The Legend of Yangchen // Avatar Yangchen", fuzzy=False)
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

        for cid in (YANGCHEN_CH1_CAPABILITY, YANGCHEN_CH2_CAPABILITY, AIRBEND_OTHER_NONLAND_CAPABILITY):
            with self.subTest(demoted=cid):
                demoted = _extended_registry(self.default_registry, demote=cid)
                demoted_ir = compile_oracle_card(
                    rec, capability_registry=demoted, capability_profile="commander_duel",
                )
                self.assertNotEqual("exact", demoted_ir.status)

    def test_fam_p1_legend_of_yangchen_negative_guards(self):
        self.assertEqual((), yangchen_ch1_dependencies((yangchen_ch1_effect(),), {"count": 1}))
        self.assertEqual((), yangchen_ch2_dependencies((yangchen_ch2_effect(),), {"count": 1}))
        self.assertEqual((), airbend_other_nonland_dependencies((airbend_other_nonland_effect(),), {"types_any": ["land"]}))
        self.assertTrue(airbend_other_nonland_dependencies((airbend_other_nonland_effect(),), airbend_other_nonland_schema()))
        self.assertTrue(yangchen_ch2_dependencies((yangchen_ch2_effect(),), yangchen_ch2_target_schema()))

    def test_fam_p1_legend_of_yangchen_full_three_chapters_transform_and_second_spell_airbend(self):
        game = self._extended_session(71401001)
        saga = self.add(game.engine, "The Legend of Yangchen // Avatar Yangchen", seat="A", zone="hand", ref="yangchen")
        opp_big = self.add(game.engine, "Hill Giant", seat="B", ref="b-giant")
        opp_small = self.add(game.engine, "Grizzly Bears", seat="B", ref="b-bears")
        own_big = self.add(game.engine, "Hill Giant", seat="A", ref="a-giant")
        opt1 = self.add(game.engine, "Opt", seat="A", zone="hand", ref="opt1")
        opt2 = self.add(game.engine, "Opt", seat="A", zone="hand", ref="opt2")
        self.prepare(game, actor="A", active="A", mana={"C": 3, "W": 2, "U": 2})
        self.checkpoint(game)

        # Cast Saga -> Chapter I: only opponent MV>=3 permanent (b-giant) is eligible!
        cast = game.act("pilot:A", {"action_id": f"cast:{saga.ref}", "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        ch1 = self.resolve(game)
        self.assertIsNotNone(ch1)
        self.assertEqual("semantic.choice", ch1.kind)
        for seat in game.state.active_seats():
            if seat == "A":
                res = game.act(f"pilot:{seat}", {"action_id": "choose", "cards": [opp_big.ref]})
            else:
                res = game.act(f"pilot:{seat}", {"action_id": "choose", "cards": []})
            self.assertTrue(res.ok, res.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[opp_big.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[opp_small.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[own_big.object_id].zone)

        with mock.patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.extended_registry):
            game = self.replay(game, load=True)

        # Chapter II: target opponent B -> accept -> B draws 3 and A draws 3!
        ch2_target = self._advance_to_player_choice(game)
        self.assertEqual("semantic.target", ch2_target.kind)
        self.assertTrue(game.act("pilot:A", {"action_id": "choose", "targets": ["B"]}).ok)
        ch2_opt = self.resolve(game)
        self.assertIsNotNone(ch2_opt)
        self.assertEqual("semantic.choice", ch2_opt.kind)
        a_hand_before = len(game.state.players["A"].zones["hand"])
        b_hand_before = len(game.state.players["B"].zones["hand"])
        self.assertTrue(game.act("pilot:A", {"action_id": "choose", "choice": "apply"}).ok)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(b_hand_before + 3, len(game.state.players["B"].zones["hand"]))
        self.assertEqual(a_hand_before + 3, len(game.state.players["A"].zones["hand"]))

        # Chapter III: auto-exiles and returns transformed as Avatar Yangchen!
        start_turn = game.state.turn_sequence
        commands = {
            "priority": {"action_id": "pass"},
            "combat.attackers": {"action_id": "attack", "attackers": {}},
            "combat.blockers": {"action_id": "block", "blocks": {}},
        }
        for _ in range(600):
            card = game.state.cards[saga.object_id]
            if (
                game.state.turn_sequence > start_turn
                and card.active_face == "Avatar Yangchen"
                and game.state.active_player == "A"
                and game.state.step == "main"
                and game.state.pending_decision is not None
                and game.state.pending_decision.kind == "priority"
                and game.state.priority_player == "A"
            ):
                break
            pending = game.state.pending_decision
            principal = game.pending_principals()[0]
            if pending.kind == "cleanup.discard":
                ctx = game.packet(principal, full=True)["decision"]["ctx"]
                cards = [row["id"] for row in ctx["hand"] if row["id"] not in ("opt1", "opt2")][:ctx["count"]]
                self.assertTrue(game.act(principal, {"action_id": "discard", "cards": cards}).ok)
                continue
            self.assertTrue(game.act(principal, commands[pending.kind]).ok)
        self.assertEqual("Avatar Yangchen", game.state.cards[saga.object_id].active_face)

        # Cast 2 spells in this turn -> second spell triggers airbend on b-bears!
        self.prepare(game, actor="A", active="A", mana={"U": 2})
        self.checkpoint(game)
        self.assertTrue(game.act("pilot:A", {"action_id": f"cast:{opt1.ref}", "pay": "auto"}).ok)
        scry1 = self.resolve(game)
        top1 = game.packet("pilot:A", full=True)["decision"]["ctx"]["objects"][0]["id"]
        self.assertEqual("semantic.choice", scry1.kind)
        self.assertTrue(game.act("pilot:A", {"action_id": "choose", "cards": {"top": [top1], "bottom": []}}).ok)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.act("pilot:A", {"action_id": f"cast:{opt2.ref}", "pay": "auto"}).ok)
        air_target = self.resolve(game)
        self.assertIsNotNone(air_target)
        self.assertEqual("semantic.target", air_target.kind)
        self.assertTrue(game.act("pilot:A", {"action_id": "choose", "targets": [opp_small.ref]}).ok)
        scry2 = self.resolve(game)
        if scry2 is not None and scry2.kind == "semantic.choice":
            top2 = game.packet("pilot:A", full=True)["decision"]["ctx"]["objects"][0]["id"]
            self.assertTrue(game.act("pilot:A", {"action_id": "choose", "cards": {"top": [top2], "bottom": []}}).ok)
            self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[opp_small.object_id].zone)
        self.assertIsNotNone(airbend_cast_option(game.state.cards[opp_small.object_id], "B"))

        with mock.patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.extended_registry):
            self.replay(game, load=True)
