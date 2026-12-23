"""P1 declaration restriction: can only attack alone (Master of Cruelties + Errantry)."""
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
from quorune.declaration_restrictions import parse_declaration_restriction_line
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class FamTailP1AloneTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-tail-p1-alone.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-tail-p1-alone.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "fam-tail-p1-alone fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 15), DeckEntry("Mountain", 15)],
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

    def _advance_to_combat_attackers(self, game):
        for _ in range(40):
            dec = game.state.pending_decision
            if dec is not None and dec.kind == "combat.attackers":
                return
            if dec is None:
                game.engine.pump()
                continue
            res = game.act(f"pilot:{dec.actors[0]}", {"action_id": "pass"})
            self.assertTrue(res.ok, res.summary)
        self.fail("Did not reach combat.attackers")

    def test_fam_tail_p1_alone_compile_exact_and_fail_closed(self):
        # Errantry: full card exact + trusted, fails closed without combat.declaration.typed_components.
        err = self.db.lookup("Errantry", fuzzy=False)
        err_ir = compile_oracle_card(err, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", err_ir.status, err_ir.material_residuals)
        progs = generated_programs(
            self.db, err, capability_registry=self.registry,
            capability_profile="commander_review", trust_level="trusted",
        )
        self.assertEqual(2, len(progs))
        self.assertTrue(all(p.trust_level == "trusted" for p in progs))
        demoted = self._demoted_registry("combat.declaration.typed_components")
        self.assertNotEqual("exact", compile_oracle_card(err, capability_registry=demoted, capability_profile="commander_review").status)

        # Master of Cruelties: static line exact (full card now compiles exact with unblocked trigger).
        moc = self.db.lookup("Master of Cruelties", fuzzy=False)
        moc_ir = compile_oracle_card(moc, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", moc_ir.status, moc_ir.material_residuals)
        self.assertEqual((), moc_ir.material_residuals)
        matched = [n for f in moc_ir.faces for n in f.nodes if n.template_id == "intrinsic-attack-only-alone-v1"]
        self.assertEqual(1, len(matched))
        self.assertTrue(matched[0].exact)

        # Negative: unsupported wording stays unparsed.
        self.assertFalse(parse_declaration_restriction_line("This creature can only block alone.").exact)
        self.assertFalse(parse_declaration_restriction_line("This creature can only attack or block alone.").exact)

    def test_fam_tail_p1_alone_intrinsic_and_errantry_live_and_replay(self):
        # 1. Intrinsic witness: alone allowed, with another creature denied, other creature alone allowed.
        g1 = self.session(71300601)
        g1.state.config.semantic_policy = "trusted_only"
        lone = self.add(g1.engine, "Lone Attacker Witness", seat="A", ref="lone")
        bear = self.add(g1.engine, "Grizzly Bears", seat="A", ref="bear")
        lone.entered_battlefield_turn_sequence = -1
        lone.acquired_control_turn_count = -1
        bear.entered_battlefield_turn_sequence = -1
        bear.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, g1, lone, actor="A", active="A")
        self._advance_to_combat_attackers(g1)
        # Negative: attacking with lone + bear is rejected.
        self.assertFalse(g1.act("pilot:A", {"action_id": "attack", "attackers": {lone.ref: "B", bear.ref: "B"}}).ok)
        # Positive: attacking with lone alone succeeds.
        self.assertTrue(g1.act("pilot:A", {"action_id": "attack", "attackers": {lone.ref: "B"}}).ok)
        self.replay(g1, load=True)

        # 2. Errantry attached: enchanted creature gets +3/+0 and can only attack alone.
        g2 = self.session(71300602)
        g2.state.config.semantic_policy = "trusted_only"
        bear_a = self.add(g2.engine, "Grizzly Bears", seat="A", ref="enc-bear")
        bear_b = self.add(g2.engine, "Hill Giant", seat="A", ref="other-giant")
        errantry = self.add(g2.engine, "Errantry", seat="A", ref="errantry")
        g2.state.cards[errantry.object_id].attached_to = bear_a.object_id
        g2.state.cards[bear_a.object_id].attachments.append(errantry.object_id)
        bear_a.entered_battlefield_turn_sequence = -1
        bear_a.acquired_control_turn_count = -1
        bear_b.entered_battlefield_turn_sequence = -1
        bear_b.acquired_control_turn_count = -1
        self.assert_closed(g2, errantry)
        self.assertEqual(5, g2.engine._numeric_stat(bear_a.object_id, "power"))
        self.assertEqual(2, g2.engine._numeric_stat(bear_a.object_id, "toughness"))
        scenario.prepare_checkpoint(self, g2, actor="A", active="A")
        self._advance_to_combat_attackers(g2)
        # Negative: attacking with enchanted bear + Hill Giant is rejected.
        self.assertFalse(g2.act("pilot:A", {"action_id": "attack", "attackers": {bear_a.ref: "B", bear_b.ref: "B"}}).ok)
        # Positive: attacking with enchanted bear alone succeeds.
        self.assertTrue(g2.act("pilot:A", {"action_id": "attack", "attackers": {bear_a.ref: "B"}}).ok)
        self.replay(g2, load=True)
