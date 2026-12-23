"""P1 unlock owner tests for Summon: Brynhildr (Chain lore-turn exile play & Gestalt Mode next-creature haste)."""
import scenario_protocol_fixture as scenario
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
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.summon_brynhildr import (
    BRYNHILDR_CH1_CAPABILITY,
    BRYNHILDR_CH23_CAPABILITY,
    brynhildr_ch1_dependencies,
    brynhildr_ch1_effect,
    brynhildr_ch23_dependencies,
    brynhildr_ch23_effect,
    brynhildr_lore_play_permission,
)
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database


def _extended_registry(base: CapabilityRegistry, *, demote: str | None = None) -> CapabilityRegistry:
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    if demote is not None:
        for entry in raw["capabilities"]:
            if entry["id"] == demote:
                entry["status"] = "implemented"
    tpl_exile = next(c for c in raw["capabilities"] if c["id"] == "permanent.exile.effect")
    tpl_delay = next(c for c in raw["capabilities"] if c["id"] == "trigger.delayed.next_creature_cast_entry_counter")
    sb_ids = {BRYNHILDR_CH1_CAPABILITY, BRYNHILDR_CH23_CAPABILITY}
    raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] not in sb_ids]
    raw["capabilities"].extend([
        {
            **tpl_exile,
            "id": BRYNHILDR_CH1_CAPABILITY,
            "status": "implemented" if demote == BRYNHILDR_CH1_CAPABILITY else "trusted",
            "applicability": {
                "summary": "Exile the top card of your library; playable during any turn a lore counter is put on this Saga.",
                "inputs": ["library top card", "source Saga incarnation lore-turn tracking"],
                "outputs": ["exiled card playable on lore turns", "exact replay"],
                "exclusions": ["off-turn play without lore counter", "departed Saga"],
            },
        },
        {
            **tpl_delay,
            "id": BRYNHILDR_CH23_CAPABILITY,
            "status": "implemented" if demote == BRYNHILDR_CH23_CAPABILITY else "trusted",
            "supported_profiles": ["traditional", "commander_duel", "commander_review"],
            "applicability": {
                "summary": "Schedule a same-turn delayed trigger giving the next creature spell you cast haste until end of turn.",
                "inputs": ["one-shot same-turn spell.cast delayed trigger", "creature spell recipient"],
                "outputs": ["temporary haste granted on entry", "exact replay"],
                "exclusions": ["noncreature spells", "subsequent creature spells", "next turn"],
            },
        },
    ])
    extended = CapabilityRegistry(raw)
    extended.mark_evidence_verified(base.evidence_fingerprint)
    return extended


class FamP1SummonBrynhildrTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-p1-summon-brynhildr.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-p1-summon-brynhildr.json"], path)
        cls.db = CardDatabase(path)
        cls.default_registry = load_default_capability_registry()
        cls.extended_registry = _extended_registry(cls.default_registry)
        cls.registry = cls.extended_registry
        cls.semantics = SemanticRegistry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "FAM P1 Summon: Brynhildr fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Mountain", 15), DeckEntry("Plains", 15)],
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
        rec = self.db.lookup("Summon: Brynhildr", fuzzy=False)
        for program in generated_programs(
            self.db,
            rec,
            capability_registry=self.extended_registry,
            capability_profile="commander_duel",
            trust_level="trusted",
        ):
            game.engine.semantics.put(program)
        return game

    def test_fam_p1_summon_brynhildr_fails_closed_under_default_registry(self):
        rec = self.db.lookup("Summon: Brynhildr", fuzzy=False)
        default_ir = compile_oracle_card(
            rec, capability_registry=self.default_registry, capability_profile="commander_duel",
        )
        self.assertEqual("exact", default_ir.status, default_ir.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        sb_ids = {BRYNHILDR_CH1_CAPABILITY, BRYNHILDR_CH23_CAPABILITY}
        raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] not in sb_ids]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(self.default_registry.evidence_fingerprint)
        ir = compile_oracle_card(
            rec, capability_registry=stripped, capability_profile="commander_duel",
        )
        self.assertNotEqual("exact", ir.status)
        self.assertEqual(2, len(ir.material_residuals))

    def test_fam_p1_summon_brynhildr_compiles_exact_under_extended_registry_and_demotes(self):
        rec = self.db.lookup("Summon: Brynhildr", fuzzy=False)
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

        for cid in (BRYNHILDR_CH1_CAPABILITY, BRYNHILDR_CH23_CAPABILITY):
            with self.subTest(demoted=cid):
                demoted = _extended_registry(self.default_registry, demote=cid)
                demoted_ir = compile_oracle_card(
                    rec, capability_registry=demoted, capability_profile="commander_duel",
                )
                self.assertNotEqual("exact", demoted_ir.status)

    def test_fam_p1_summon_brynhildr_negative_guards(self):
        self.assertTrue(brynhildr_ch1_dependencies((brynhildr_ch1_effect(),), None))
        self.assertEqual((), brynhildr_ch1_dependencies((brynhildr_ch1_effect(),), {"count": 1}))
        self.assertTrue(brynhildr_ch23_dependencies((brynhildr_ch23_effect(),), None))
        self.assertEqual((), brynhildr_ch23_dependencies((brynhildr_ch23_effect(),), {"count": 1}))

    def test_fam_p1_summon_brynhildr_ch1_exile_play_and_ch2_next_creature_haste(self):
        game = self._extended_session(71401101)
        saga = self.add(game.engine, "Summon: Brynhildr", seat="A", zone="hand", ref="brynhildr")
        top_bears = self.add(game.engine, "Grizzly Bears", seat="A", zone="library", ref="top-bears")
        hand_giant = self.add(game.engine, "Hill Giant", seat="A", zone="hand", ref="hand-giant")
        # Ensure top_bears is strictly on top of A's library.
        lib = game.state.players["A"].zones["library"]
        lib.remove(top_bears.object_id)
        lib.insert(0, top_bears.object_id)
        scenario.prepare_checkpoint(self, game, actor="A", active="A", mana={"C": 3, "R": 1})

        # Cast Summon: Brynhildr -> resolves -> Chapter I exiles top-bears (playable THIS turn!).
        cast = game.act("pilot:A", {"action_id": f"cast:{saga.ref}", "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        self.assertIsNone(self.resolve(game))
        exiled = game.state.cards[top_bears.object_id]
        self.assertEqual("exile", exiled.zone)
        self.assertIsNotNone(brynhildr_lore_play_permission(game.engine, "A", exiled))

        with mock.patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.extended_registry):
            game = self.replay(game, load=True)

        # Advance to opponent's turn -> NO lore counter placed this turn -> permission is None!
        commands = {
            "priority": {"action_id": "pass"},
            "combat.attackers": {"action_id": "attack", "attackers": {}},
            "combat.blockers": {"action_id": "block", "blocks": {}},
        }
        start_turn = game.state.turn_sequence
        for _ in range(600):
            if (
                game.state.turn_sequence > start_turn
                and game.state.active_player == "B"
                and game.state.step == "main"
            ):
                break
            pending = game.state.pending_decision
            principal = game.pending_principals()[0]
            if pending.kind == "cleanup.discard":
                ctx = game.packet(principal, full=True)["decision"]["ctx"]
                cards = [row["id"] for row in ctx["hand"] if row["id"] != hand_giant.ref][:ctx["count"]]
                self.assertTrue(game.act(principal, {"action_id": "discard", "cards": cards}).ok)
                continue
            self.assertTrue(game.act(principal, commands[pending.kind]).ok)
        self.assertIsNone(brynhildr_lore_play_permission(game.engine, "A", game.state.cards[top_bears.object_id]))

        # Advance to A's next turn -> lore counter 2 placed -> permission returns AND Ch II schedules haste!
        for _ in range(600):
            if (
                game.state.active_player == "A"
                and game.state.step == "main"
                and game.state.cards[saga.object_id].counters.get("lore", 0) == 2
                and not game.state.stack
                and game.state.pending_decision is not None
                and game.state.pending_decision.kind == "priority"
                and game.state.priority_player == "A"
            ):
                break
            pending = game.state.pending_decision
            principal = game.pending_principals()[0]
            if pending.kind == "cleanup.discard":
                ctx = game.packet(principal, full=True)["decision"]["ctx"]
                cards = [row["id"] for row in ctx["hand"] if row["id"] != hand_giant.ref][:ctx["count"]]
                self.assertTrue(game.act(principal, {"action_id": "discard", "cards": cards}).ok)
                continue
            self.assertTrue(game.act(principal, commands[pending.kind]).ok)

        self.assertEqual(2, game.state.cards[saga.object_id].counters.get("lore", 0))
        self.assertIsNotNone(brynhildr_lore_play_permission(game.engine, "A", game.state.cards[top_bears.object_id]))

        # Cast exiled top-bears -> delayed haste trigger fires -> top-bears enters WITH Haste!
        scenario.prepare_checkpoint(self, game, actor="A", active="A", mana={"C": 6, "G": 1, "R": 1})
        cast_exiled = game.act("pilot:A", {"action_id": f"cast:{top_bears.ref}", "pay": "auto"})
        self.assertTrue(cast_exiled.ok, cast_exiled.summary)
        self.assertIsNone(self.resolve(game))
        bears_card = game.state.cards[top_bears.object_id]
        self.assertEqual("battlefield", bears_card.zone)
        self.assertIn("haste", [k.casefold() for k in game.engine._effective_card_data(bears_card).get("keywords", ())])

        # Second creature cast same turn (hand-giant) does NOT get haste (one-shot consumed)!
        cast_second = game.act("pilot:A", {"action_id": f"cast:{hand_giant.ref}", "pay": "auto"})
        self.assertTrue(cast_second.ok, cast_second.summary)
        self.assertIsNone(self.resolve(game))
        giant_card = game.state.cards[hand_giant.object_id]
        self.assertEqual("battlefield", giant_card.zone)
        self.assertNotIn("haste", [k.casefold() for k in game.engine._effective_card_data(giant_card).get("keywords", ())])

        with mock.patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.extended_registry):
            self.replay(game, load=True)
