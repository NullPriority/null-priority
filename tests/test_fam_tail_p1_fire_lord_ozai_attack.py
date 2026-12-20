"""P1 Fire Lord Ozai attack trigger: optional sacrifice another creature -> combat-retained red mana."""
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class FamTailP1FireLordOzaiAttackTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-tail-p1-fire-lord-ozai-attack.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-tail-p1-fire-lord-ozai-attack.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "fam-tail-p1-fire-lord-ozai-attack fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 10), DeckEntry("Swamp", 10), DeckEntry("Mountain", 10)],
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

    def _step_until(self, game, predicate, *, limit=80):
        for _ in range(limit):
            if predicate(game):
                return
            dec = game.state.pending_decision
            if dec is None:
                game.engine.pump()
                continue
            if dec.kind == "combat.blockers":
                res = game.act(f"pilot:{dec.actors[0]}", {"action_id": "block", "blocks": {}})
                self.assertTrue(res.ok, res.summary)
                continue
            if dec.kind == "semantic.choice":
                return
            res = game.act(f"pilot:{dec.actors[0]}", {"action_id": "pass"})
            self.assertTrue(res.ok, res.summary)
        self.fail(f"Did not satisfy predicate (at {game.state.phase}/{game.state.step})")

    def test_fam_tail_p1_fire_lord_ozai_attack_compiles_exact_and_reduces_residuals(self):
        # Fire Lord Ozai is now exact under default registry; stripping free_one leaves only {6}: residual.
        from quorune.opponent_library_exile_model import FREE_ONE_TURN_PLAY_CAPABILITY
        ozai = self.db.lookup("Fire Lord Ozai", fuzzy=False)
        full_ir = compile_oracle_card(ozai, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", full_ir.status, full_ir.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        raw["capabilities"] = [row for row in raw["capabilities"] if row["id"] != FREE_ONE_TURN_PLAY_CAPABILITY]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(self.registry.evidence_fingerprint)
        ozai_ir = compile_oracle_card(ozai, capability_registry=stripped, capability_profile="commander_review")
        self.assertEqual(1, len(ozai_ir.material_residuals))
        self.assertEqual("dependency_contract", ozai_ir.material_residuals[0].kind)
        triggers = [n for f in ozai_ir.faces for n in f.nodes if n.kind == "triggered_ability"]
        self.assertEqual(1, len(triggers))
        self.assertTrue(triggers[0].exact)

        # Synthetic witness: 100% exact + trusted + clean binding + fail-closed demotion.
        witness = self.db.lookup("Ozai Attack Mana Witness", fuzzy=False)
        ir = compile_oracle_card(witness, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        progs = generated_programs(
            self.db, witness, capability_registry=self.registry,
            capability_profile="commander_review", trust_level="trusted",
        )
        self.assertEqual(1, len(progs))
        bound = bind_semantic_program_runtime(progs[0], capability_registry=self.registry, profile="commander_review")
        self.assertEqual([], bound["blockers"])
        for cap in (
            "quantity_expression.resolution_paid_creature_stat",
            "mana.production.player_attack_combat_retained",
            "choice.affected_player.fixed_sacrifice",
        ):
            demoted = self._demoted_registry(cap)
            self.assertNotEqual(
                "exact",
                compile_oracle_card(witness, capability_registry=demoted, capability_profile="commander_review").status,
                cap,
            )

    def test_fam_tail_p1_ozai_attack_sacrifice_retains_red_until_end_of_combat_and_replays(self):
        game = self.session(71301001)
        game.state.config.semantic_policy = "trusted_only"
        witness = self.add(game.engine, "Ozai Attack Mana Witness", seat="A", ref="ozai-w")
        giant = self.add(game.engine, "Hill Giant", seat="A", ref="giant")
        for c in (witness, giant):
            c.entered_battlefield_turn_sequence = -1
            c.acquired_control_turn_count = -1
            c.tapped = False
        self.assert_closed(game, witness)
        self.prepare(game, actor="A", active="A")
        self.checkpoint(game)

        self._advance_to_combat_attackers(game)
        self.assertTrue(game.act("pilot:A", {"action_id": "attack", "attackers": {witness.ref: "B"}}).ok)
        self._step_until(game, lambda s: False)
        dec = game.state.pending_decision
        self.assertIsNotNone(dec)
        self.assertEqual("semantic.choice", dec.kind)
        # Negative: cannot sacrifice the attacking source itself.
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "cards": [witness.ref]}).ok)
        # Positive: sacrifice Hill Giant (power 3) -> +3 {R} retained until end of combat.
        res = game.act("pilot:A", {"action_id": "choose", "cards": [giant.ref]})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual("graveyard", game.state.cards[giant.object_id].zone)
        self.assertEqual(3, game.state.players["A"].mana_pool["R"])

        # Crossing declare_attackers -> declare_blockers -> combat_damage keeps all 3 {R}.
        self._step_until(game, lambda s: s.state.phase == "combat" and s.state.step == "combat_damage")
        self.assertEqual(3, game.state.players["A"].mana_pool["R"])
        # Crossing end of combat empties the retained red mana.
        self._step_until(game, lambda s: s.state.phase == "postcombat_main")
        self.assertEqual(0, game.state.players["A"].mana_pool["R"])
        self.replay(game, load=True)

    def test_fam_tail_p1_ozai_attack_decline_and_replay(self):
        game = self.session(71301002)
        game.state.config.semantic_policy = "trusted_only"
        witness = self.add(game.engine, "Ozai Attack Mana Witness", seat="A", ref="ozai-w")
        giant = self.add(game.engine, "Hill Giant", seat="A", ref="giant")
        for c in (witness, giant):
            c.entered_battlefield_turn_sequence = -1
            c.acquired_control_turn_count = -1
            c.tapped = False
        self.prepare(game, actor="A", active="A")
        self.checkpoint(game)

        self._advance_to_combat_attackers(game)
        self.assertTrue(game.act("pilot:A", {"action_id": "attack", "attackers": {witness.ref: "B"}}).ok)
        self._step_until(game, lambda s: False)
        dec = game.state.pending_decision
        self.assertIsNotNone(dec)
        self.assertEqual("semantic.choice", dec.kind)
        res = game.act("pilot:A", {"action_id": "choose", "cards": []})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual("battlefield", game.state.cards[giant.object_id].zone)
        self.assertEqual(0, game.state.players["A"].mana_pool["R"])
        self.replay(game, load=True)
