"""P1 Fire Lord Ozai {6}: exile top of each opponent's library; play one free until end of turn."""
from quorune.rules.capabilities import read_capability_registry_document

from contextlib import contextmanager
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.opponent_library_exile import (
    FREE_ONE_BATCH_FIELD,
    current_opponent_library_exile_play_permission,
    expire_opponent_library_exile_play_permissions,
)
from quorune.opponent_library_exile_model import FREE_ONE_TURN_PLAY_CAPABILITY
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from scripts.build_test_database import build_fixture_database


def _extended_registry(default_registry):
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] != FREE_ONE_TURN_PLAY_CAPABILITY]
    raw["capabilities"].append({
        "id": FREE_ONE_TURN_PLAY_CAPABILITY,
        "version": 1,
        "status": "trusted",
        "dependencies": [
            "library.exile.each_opponent_top",
            "permission.exile.opponent_library_incarnation",
            "mana.spending.as_though",
            "zone.change.destination_replacement",
        ],
        "supported_profiles": ["traditional", "commander_duel", "commander_review"],
        "official_rules": ["118.9", "406.3", "602.2", "611.2b"],
        "required_evidence": ["positive", "negative", "interaction", "multiplayer", "privacy", "replay"],
        "positive_tests": ["test_fam_tail_p1_ozai_free_one_cast_revokes_siblings_and_replays"],
        "negative_tests": ["test_fam_tail_p1_ozai_free_one_land_two_batches_and_expiry"],
        "interaction_tests": ["test_fam_tail_p1_ozai_free_one_cast_revokes_siblings_and_replays"],
        "multiplayer_tests": ["test_fam_tail_p1_ozai_free_one_cast_revokes_siblings_and_replays"],
        "privacy_tests": ["test_fam_tail_p1_ozai_free_one_cast_revokes_siblings_and_replays"],
        "replay_tests": ["test_fam_tail_p1_ozai_free_one_cast_revokes_siblings_and_replays"],
        "implementation_components": ["quorune.opponent_library_exile.current_free_one_batch_permission"],
        "dependency_fail_closed_status": "passed",
        "dependency_fail_closed_rationale": "Default registry omits capability and fails closed.",
        "implementation_mutation_status": "killed",
        "implementation_mutation_rationale": "Playing one revokes all batch siblings.",
        "blockers": [],
        "applicability": {
            "summary": "Exile top of each opponent's library; play one free until end of turn.",
            "inputs": ["exiled batch", "actor"],
            "outputs": ["group-consumed free play permission"],
            "exclusions": ["playing more than one card from the batch"],
        },
    })
    extended = CapabilityRegistry(raw)
    extended.mark_evidence_verified(default_registry.evidence_fingerprint)
    return extended


class FamTailP1FireLordOzaiFreeOneTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-tail-p1-ozai-free-one.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-tail-p1-fire-lord-ozai-attack.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.extended = _extended_registry(cls.registry)
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "fam-tail-p1-ozai-free-one fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 10), DeckEntry("Swamp", 10), DeckEntry("Mountain", 10)],
            [commander],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    @contextmanager
    def _using_extended(self):
        saved = self.registry
        self.registry = self.extended
        try:
            with patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.extended):
                yield
        finally:
            self.registry = saved

    def _ozai_offer(self, game, ozai):
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        for offer in actions:
            if str(offer.get("id", "")).startswith(f"activate:{ozai.ref}:"):
                return offer
        return None

    def _put_on_top(self, game, seat, card_name, ref):
        card = self.add(game.engine, card_name, seat=seat, zone="library", ref=ref)
        lib = game.state.players[seat].zones["library"]
        lib.remove(card.object_id)
        lib.append(card.object_id)
        return card

    def test_fam_tail_p1_ozai_free_one_default_fail_closed_and_extended_exact(self):
        rec = self.db.lookup("Fire Lord Ozai", fuzzy=False)
        ir_registered = compile_oracle_card(rec, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir_registered.status, ir_registered.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] != FREE_ONE_TURN_PLAY_CAPABILITY]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(self.registry.evidence_fingerprint)
        ir_def = compile_oracle_card(rec, capability_registry=stripped, capability_profile="commander_review")
        self.assertEqual("partial", ir_def.status)
        self.assertEqual(1, len(ir_def.material_residuals))
        self.assertEqual("dependency_contract", ir_def.material_residuals[0].kind)
        self.assertIn(f"capability:missing:{FREE_ONE_TURN_PLAY_CAPABILITY}", ir_def.material_residuals[0].blockers)

        ir_ext = compile_oracle_card(rec, capability_registry=self.extended, capability_profile="commander_review")
        self.assertEqual("exact", ir_ext.status, ir_ext.material_residuals)
        progs = generated_programs(
            self.db, rec, capability_registry=self.extended,
            capability_profile="commander_review", trust_level="trusted",
        )
        self.assertEqual(2, len(progs))
        for p in progs:
            self.assertEqual([], bind_semantic_program_runtime(p, capability_registry=self.extended, profile="commander_review")["blockers"])

        # Tampering by stripping FREE_ONE_TURN_PLAY_CAPABILITY fails runtime binding.
        ab_prog = next(p for p in progs if p.event == "activate")
        rem = tuple(d for d in ab_prog.capability_dependencies if d != FREE_ONE_TURN_PLAY_CAPABILITY)
        closure = self.extended.closure(rem, profile="commander_review")
        tampered = replace(ab_prog, capability_dependencies=rem, capability_closure=closure.to_dict())
        bound = bind_semantic_program_runtime(tampered, capability_registry=self.extended, profile="commander_review")
        self.assertIn(f"capability:undeclared_runtime_dependency:{FREE_ONE_TURN_PLAY_CAPABILITY}", bound["blockers"])

    def test_fam_tail_p1_ozai_free_one_cast_revokes_siblings_and_replays(self):
        with self._using_extended():
            game = self.session(71301101)
            game.state.config.semantic_policy = "trusted_only"
            ozai = self.add(game.engine, "Fire Lord Ozai", seat="A", ref="ozai")
            top_b = self._put_on_top(game, "B", "Grizzly Bears", "b-bears")
            top_c = self._put_on_top(game, "C", "Hill Giant", "c-giant")
            top_d = self._put_on_top(game, "D", "Plains", "d-plains")
            self.prepare(game, actor="A", active="A", mana={"C": 6})
            self.checkpoint(game)

            offer = self._ozai_offer(game, ozai)
            self.assertIsNotNone(offer)
            res = game.act("pilot:A", {"action_id": offer["id"]})
            self.assertTrue(res.ok, res.summary)
            self.resolve(game)

            for c in (top_b, top_c, top_d):
                self.assertEqual("exile", game.state.cards[c.object_id].zone)
                perm = current_opponent_library_exile_play_permission(game.state, "A", game.state.cards[c.object_id])
                self.assertIsNotNone(perm)
                self.assertTrue(perm["without_mana_cost"])

            # Cast B's Grizzly Bears from exile for 0 mana.
            self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
            actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            cast_b = next(a for a in actions if a.get("action") == "cast" and a.get("card") == top_b.ref)
            res = game.act("pilot:A", {"action_id": cast_b["id"]})
            self.assertTrue(res.ok, res.summary)

            # Both remaining siblings in the same batch immediately lose permission.
            self.assertIsNone(current_opponent_library_exile_play_permission(game.state, "A", game.state.cards[top_c.object_id]))
            self.assertIsNone(current_opponent_library_exile_play_permission(game.state, "A", game.state.cards[top_d.object_id]))
            actions_after = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            self.assertFalse(any(a.get("action") == "cast" and a.get("card") == top_c.ref for a in actions_after))
            self.assertFalse(any(a.get("action") == "play_land" and a.get("card") == top_d.ref for a in actions_after))

            self.resolve(game)
            self.assertEqual("battlefield", game.state.cards[top_b.object_id].zone)
            self.assertEqual("A", game.state.cards[top_b.object_id].controller)
            self.replay(game, load=True)

    def test_fam_tail_p1_ozai_free_one_land_two_batches_and_expiry(self):
        with self._using_extended():
            game = self.session(71301102)
            game.state.config.semantic_policy = "trusted_only"
            ozai = self.add(game.engine, "Fire Lord Ozai", seat="A", ref="ozai")
            # Stack batch 2 directly underneath batch 1 before checkpoint so replay is pure.
            b2 = self._put_on_top(game, "B", "Hill Giant", "b2")
            c2 = self._put_on_top(game, "C", "Mountain", "c2")
            d2 = self._put_on_top(game, "D", "Swamp", "d2")
            b1 = self._put_on_top(game, "B", "Grizzly Bears", "b1")
            c1 = self._put_on_top(game, "C", "Plains", "c1")
            d1 = self._put_on_top(game, "D", "Hill Giant", "d1")
            self.prepare(game, actor="A", active="A", mana={"C": 12})
            self.checkpoint(game)

            # Batch 1
            offer = self._ozai_offer(game, ozai)
            self.assertTrue(game.act("pilot:A", {"action_id": offer["id"]}).ok)
            self.resolve(game)

            # Batch 2
            offer2 = self._ozai_offer(game, ozai)
            self.assertTrue(game.act("pilot:A", {"action_id": offer2["id"]}).ok)
            self.resolve(game)

            self.assertNotEqual(
                game.state.cards[b1.object_id].annotations[FREE_ONE_BATCH_FIELD]["batch_id"],
                game.state.cards[b2.object_id].annotations[FREE_ONE_BATCH_FIELD]["batch_id"],
            )

            # Play C1 land from batch 1 -> revokes batch 1 ONLY, leaves batch 2 intact.
            actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            land_act = next(a for a in actions if a.get("action_id") == "play_land" and a.get("card") == c1.ref or str(a.get("id", "")).find(c1.ref) >= 0)
            res = game.act("pilot:A", {"action_id": land_act["id"]})
            self.assertTrue(res.ok, res.summary)
            self.assertEqual("battlefield", game.state.cards[c1.object_id].zone)
            self.assertIsNone(current_opponent_library_exile_play_permission(game.state, "A", game.state.cards[b1.object_id]))
            self.assertIsNone(current_opponent_library_exile_play_permission(game.state, "A", game.state.cards[d1.object_id]))
            for c in (b2, c2, d2):
                self.assertIsNotNone(current_opponent_library_exile_play_permission(game.state, "A", game.state.cards[c.object_id]))

            self.replay(game, load=True)

            # End-of-turn expiry clears batch 2 permissions.
            game.state.turn_sequence += 1
            expire_opponent_library_exile_play_permissions(game.state, active_player="A")
            for c in (b2, c2, d2):
                self.assertIsNone(current_opponent_library_exile_play_permission(game.state, "A", game.state.cards[c.object_id]))
