"""Wave 2 unlocks for fam_tail_other: Putrid Warrior, Run Ashore, Silumgar Assassin."""
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.declaration_restrictions import parse_declaration_restriction_line
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class FamTailWave2Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-tail-wave2.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-tail-wave2.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "fam-tail-wave2 fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 10), DeckEntry("Island", 10), DeckEntry("Swamp", 10)],
            [commander],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _demoted_registry(self, capability_id):
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for entry in raw["capabilities"]:
            if entry["id"] == capability_id:
                entry["status"] = "implemented"
        demoted = CapabilityRegistry(raw)
        demoted.mark_evidence_verified(self.registry.evidence_fingerprint)
        return demoted

    def test_fam_tail_wave2_compile_exact_trusted_and_fail_closed(self):
        cases = (
            ("Putrid Warrior", 1, "choice.modal.fixed_nonrepeating"),
            ("Run Ashore", 1, "choice.target_owner.library_position"),
            ("Silumgar Assassin", 3, "combat.declaration.typed_components"),
        )
        for name, expected_count, required_cap in cases:
            with self.subTest(card=name):
                record = self.db.lookup(name, fuzzy=False)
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
                self.assertEqual(expected_count, len(programs))
                self.assertTrue(all(p.trust_level == "trusted" for p in programs))
                demoted = self._demoted_registry(required_cap)
                demoted_ir = compile_oracle_card(
                    record,
                    capability_registry=demoted,
                    capability_profile="commander_review",
                )
                self.assertNotEqual("exact", demoted_ir.status)
                self.assertTrue(demoted_ir.material_residuals)

    def test_fam_tail_wave2_negative_guards(self):
        # Negative: unsupported wording (e.g., toughness instead of power) stays unparsed.
        bad = parse_declaration_restriction_line(
            "Creatures with toughness greater than this creature's power can't block it."
        )
        self.assertFalse(bad.exact)

    def _advance_to_combat_attackers(self, game):
        for _ in range(40):
            dec = game.state.pending_decision
            if dec is not None and dec.kind == "combat.attackers":
                return
            if dec is None:
                game.engine.pump()
                continue
            actor = dec.actors[0]
            res = game.act(f"pilot:{actor}", {"action_id": "pass"})
            self.assertTrue(res.ok, res.summary)
        self.fail("Did not reach combat.attackers")

    def _advance_to_combat_blockers(self, game):
        for _ in range(40):
            dec = game.state.pending_decision
            if dec is not None and dec.kind == "combat.blockers":
                return
            if dec is None:
                game.engine.pump()
                continue
            actor = dec.actors[0]
            if dec.kind == "semantic.choice":
                res = game.act(f"pilot:{actor}", {"action_id": "choose", "modes": ["mode_1"]})
            else:
                res = game.act(f"pilot:{actor}", {"action_id": dec.allowed_actions[0]})
            self.assertTrue(res.ok, f"{dec.kind} {dec.allowed_actions}: {res.summary}")
        self.fail("Did not reach combat.blockers")

    def test_fam_tail_silumgar_assassin_blocks_greater_power_denied_equal_allowed(self):
        game = self.session(71300201)
        game.state.config.semantic_policy = "trusted_only"
        assassin = self.add(game.engine, "Silumgar Assassin", seat="A", ref="assassin")
        assassin.entered_battlefield_turn_sequence = -1
        assassin.acquired_control_turn_count = -1
        self.assert_closed(game, assassin)
        giant = self.add(game.engine, "Hill Giant", seat="B", ref="b-giant")  # 3/3 > 2 power
        bear = self.add(game.engine, "Grizzly Bears", seat="B", ref="b-bear")  # 2/2 == 2 power
        self.prepare(game, actor="A", active="A")
        self.checkpoint(game)
        self._advance_to_combat_attackers(game)
        self.assertTrue(game.act("pilot:A", {"action_id": "attack", "attackers": {assassin.ref: "B"}}).ok)
        self._advance_to_combat_blockers(game)
        # Negative: declaring Hill Giant (power 3 > 2) to block Silumgar Assassin is rejected.
        bad = game.act("pilot:B", {"action_id": "block", "blocks": {giant.ref: assassin.ref}})
        self.assertFalse(bad.ok)
        # Positive: declaring Grizzly Bears (power 2 == 2) to block succeeds.
        good = game.act("pilot:B", {"action_id": "block", "blocks": {bear.ref: assassin.ref}})
        self.assertTrue(good.ok, good.summary)
        self.replay(game, load=True)

    def test_fam_tail_putrid_warrior_damage_trigger_modes_and_replay(self):
        for mode, delta_a, delta_b in (("mode_1", -1, -3), ("mode_2", +1, -1)):
            with self.subTest(mode=mode):
                game = self.session(71300202 if mode == "mode_1" else 71300212)
                game.state.config.semantic_policy = "trusted_only"
                pw = self.add(game.engine, "Putrid Warrior", seat="A", ref="pw")
                pw.entered_battlefield_turn_sequence = -1
                pw.acquired_control_turn_count = -1
                self.assert_closed(game, pw)
                self.prepare(game, actor="A", active="A")
                life_a = game.state.players["A"].life
                life_b = game.state.players["B"].life
                self.checkpoint(game)
                self._advance_to_combat_attackers(game)
                self.assertTrue(game.act("pilot:A", {"action_id": "attack", "attackers": {pw.ref: "B"}}).ok)
                # B has no creatures, so engine advances directly through combat damage to Putrid Warrior's modal trigger.
                prompt = None
                for _ in range(40):
                    dec = game.state.pending_decision
                    if dec is None:
                        game.engine.pump()
                        continue
                    if dec.kind in ("semantic.target", "semantic.choice"):
                        prompt = dec
                        break
                    actor = dec.actors[0]
                    action = "pass" if "pass" in dec.allowed_actions else dec.allowed_actions[0]
                    self.assertTrue(game.act(f"pilot:{actor}", {"action_id": action}).ok)
                self.assertIsNotNone(prompt, "Expected Putrid Warrior modal choice prompt")
                res = game.act("pilot:A", {"action_id": "choose", "modes": [mode]})
                self.assertTrue(res.ok, res.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(life_a + delta_a, game.state.players["A"].life)
                self.assertEqual(life_b + delta_b, game.state.players["B"].life)
                self.replay(game, load=True)

    def test_fam_tail_run_ashore_both_modes_owner_library_choice_and_replay(self):
        game = self.session(71300203)
        game.state.config.semantic_policy = "trusted_only"
        spell = self.add(game.engine, "Run Ashore", seat="A", zone="hand", ref="run-ashore")
        self.assert_closed(game, spell)
        b_perm1 = self.add(game.engine, "Grizzly Bears", seat="B", ref="b-perm1")
        b_perm2 = self.add(game.engine, "Hill Giant", seat="B", ref="b-perm2")
        self.prepare(game, actor="A", active="A", mana={"U": 2, "C": 4})
        self.checkpoint(game)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        cast_act = next(a for a in actions if spell.ref in str(a.get("id", "")))
        res = game.act(
            "pilot:A",
            {
                "action_id": cast_act["id"],
                "modes": ["mode_1", "mode_2"],
                "targets": [
                    {"group": "mode_1_target_1", "ref": b_perm1.ref},
                    {"group": "mode_2_target_1", "ref": b_perm2.ref},
                ],
            },
        )
        self.assertTrue(res.ok, res.summary)
        prompt = self.resolve(game)
        self.assertIsNotNone(prompt)
        self.assertEqual("semantic.choice", prompt.kind)
        # Owner (seat B) chooses top or bottom for b_perm1.
        self.assertEqual(["B"], list(prompt.actors))
        chosen = game.act("pilot:B", {"action_id": "choose", "choice": "bottom"})
        self.assertTrue(chosen.ok, chosen.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("library", game.state.cards[b_perm1.object_id].zone)
        self.assertEqual(b_perm1.object_id, game.state.players["B"].zones["library"][0])
        self.assertEqual("hand", game.state.cards[b_perm2.object_id].zone)
        self.replay(game, load=True)
