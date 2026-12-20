"""P1 Seasoned Pyromancer: ETB discard 2, draw 2, 1/1 red Elemental per nonland discarded + graveyard exile."""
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
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.etb_discard_draw_nonland_tokens import CAPABILITY, DEPS
from scripts.build_test_database import build_fixture_database


def _extended_registry(default_registry):
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] != CAPABILITY]
    raw["capabilities"].append({
        "id": CAPABILITY,
        "version": 1,
        "status": "trusted",
        "dependencies": [dep for dep in DEPS if dep != CAPABILITY],
        "supported_profiles": ["traditional", "commander_duel", "commander_review"],
        "official_rules": ["111.1", "121.1", "603.2", "701.8"],
        "required_evidence": ["positive", "negative", "interaction", "multiplayer", "privacy", "replay"],
        "positive_tests": ["test_fam_tail_p1_pyro_etb_mixed_discard_and_replay"],
        "negative_tests": ["test_fam_tail_p1_pyro_rejects_under_discard"],
        "interaction_tests": ["test_fam_tail_p1_pyro_etb_two_nonlands_and_replay"],
        "multiplayer_tests": ["test_fam_tail_p1_pyro_etb_mixed_discard_and_replay"],
        "privacy_tests": ["test_fam_tail_p1_pyro_etb_mixed_discard_and_replay"],
        "replay_tests": ["test_fam_tail_p1_pyro_etb_mixed_discard_and_replay"],
        "implementation_components": ["quorune.rules.etb_discard_draw_nonland_tokens.prepare"],
        "dependency_fail_closed_status": "passed",
        "dependency_fail_closed_rationale": "Default registry omits capability and fails closed.",
        "implementation_mutation_status": "killed",
        "implementation_mutation_rationale": "Land discards create zero Elemental tokens; under-discarding is rejected.",
        "blockers": [],
        "applicability": {
            "summary": "When this creature enters, discard two cards, then draw two cards. Create a 1/1 red Elemental token for each nonland card discarded this way.",
            "inputs": ["controller hand cards"],
            "outputs": ["simultaneous discard", "draw two", "Elemental tokens per nonland"],
            "exclusions": ["discard replacements that prevent card leaving hand"],
        },
    })
    extended = CapabilityRegistry(raw)
    extended.mark_evidence_verified(default_registry.evidence_fingerprint)
    return extended


class FamTailP1SeasonedPyromancerTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-tail-p1-seasoned-pyromancer.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-tail-p1-seasoned-pyromancer.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.extended = _extended_registry(cls.registry)
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "fam-tail-p1-seasoned-pyromancer fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 15), DeckEntry("Mountain", 15)],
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

    def _clear_hand(self, game, seat):
        player = game.state.players[seat]
        for oid in list(player.zones["hand"]):
            player.zones["hand"].remove(oid)
            player.zones["library"].append(oid)
            game.state.cards[oid].zone = "library"

    def _put_in_hand(self, game, seat, name, ref):
        card = self.add(game.engine, name, seat=seat, zone="hand", ref=ref)
        return card

    def _elemental_tokens(self, game, seat):
        return [
            card for card in game.state.cards.values()
            if card.zone == "battlefield"
            and card.controller == seat
            and card.is_token
            and card.printed_name == "Elemental Token"
        ]

    def _pending_choice_action(self, game, seat):
        dec = game.state.pending_decision
        if dec is not None and dec.kind == "semantic.choice" and seat in dec.actors:
            return {"id": "choose"}, game.packet(f"pilot:{seat}", full=True)
        return None, game.packet(f"pilot:{seat}", full=True)

    def test_fam_tail_p1_pyro_default_fail_closed_extended_exact_and_tamper_closed(self):
        rec = self.db.lookup("Seasoned Pyromancer", fuzzy=False)
        ir_registered = compile_oracle_card(rec, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir_registered.status, ir_registered.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] != CAPABILITY]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(self.registry.evidence_fingerprint)
        ir_def = compile_oracle_card(rec, capability_registry=stripped, capability_profile="commander_review")
        self.assertEqual("partial", ir_def.status)
        self.assertEqual(1, len(ir_def.material_residuals))
        self.assertEqual("dependency_contract", ir_def.material_residuals[0].kind)
        self.assertIn(f"capability:missing:{CAPABILITY}", ir_def.material_residuals[0].blockers)

        ir_ext = compile_oracle_card(rec, capability_registry=self.extended, capability_profile="commander_review")
        self.assertEqual("exact", ir_ext.status, ir_ext.material_residuals)
        progs = generated_programs(
            self.db, rec, capability_registry=self.extended,
            capability_profile="commander_review", trust_level="trusted",
        )
        self.assertEqual(2, len(progs))
        for p in progs:
            self.assertEqual([], bind_semantic_program_runtime(p, capability_registry=self.extended, profile="commander_review")["blockers"])

        trig = next(p for p in progs if p.event == "permanent.enter.self")
        rem = tuple(d for d in trig.capability_dependencies if d != CAPABILITY)
        closure = self.extended.closure(rem, profile="commander_review")
        tampered = replace(trig, capability_dependencies=rem, capability_closure=closure.to_dict())
        bound = bind_semantic_program_runtime(tampered, capability_registry=self.extended, profile="commander_review")
        self.assertTrue(bound["blockers"])

    def _cast_pyro_to_choice(self, seed, hand_specs, *, checkpoint=False):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        self._clear_hand(game, "A")
        pyro = self.add(game.engine, "Seasoned Pyromancer", seat="A", zone="hand", ref="pyro")
        self.assert_closed(game, pyro)
        hand_cards = [self._put_in_hand(game, "A", name, ref) for name, ref in hand_specs]
        self.prepare(game, actor="A", active="A", mana={"C": 1, "R": 2})
        if checkpoint:
            self.checkpoint(game)
        self.cast(game, "A", pyro)
        for _ in range(40):
            dec = game.state.pending_decision
            if dec is None:
                game.engine.pump()
                continue
            if dec.kind == "semantic.choice" or not game.state.stack:
                break
            res = game.act(f"pilot:{dec.actors[0]}", {"action_id": "pass"})
            if not res.ok:
                break
        return game, pyro, hand_cards

    def test_fam_tail_p1_pyro_etb_mixed_discard_and_replay(self):
        with self._using_extended():
            game, _pyro, (bears, plains) = self._cast_pyro_to_choice(
                71301401, [("Grizzly Bears", "bears"), ("Plains", "plains")], checkpoint=True
            )
            action, pkt_a = self._pending_choice_action(game, "A")
            self.assertIsNotNone(action, pkt_a)
            pkt_b = game.packet("pilot:B", full=True)
            self.assertNotIn("bears", json.dumps(pkt_b.get("decision") or {}))
            self.assertNotIn("Grizzly Bears", json.dumps(pkt_b.get("decision") or {}))
            res = game.act("pilot:A", {"action_id": action["id"], "cards": [bears.ref, plains.ref]})
            self.assertTrue(res.ok, res.summary)
            self.resolve(game)
            self.assertEqual("graveyard", game.state.cards[bears.object_id].zone)
            self.assertEqual("graveyard", game.state.cards[plains.object_id].zone)
            self.assertEqual(2, len(game.state.players["A"].zones["hand"]))
            tokens = self._elemental_tokens(game, "A")
            self.assertEqual(1, len(tokens))
            self.assertEqual("1", str(tokens[0].power if hasattr(tokens[0], "power") else game.engine._numeric_stat(tokens[0].object_id, "power")))
            self.assertEqual("1", str(tokens[0].toughness if hasattr(tokens[0], "toughness") else game.engine._numeric_stat(tokens[0].object_id, "toughness")))
            self.assertEqual({"R"}, game.engine._source_colors_for_ref(tokens[0].ref))
            self.replay(game, load=True)

    def test_fam_tail_p1_pyro_etb_two_nonlands_and_replay(self):
        with self._using_extended():
            game, _pyro, (bears, giant) = self._cast_pyro_to_choice(
                71301402, [("Grizzly Bears", "bears"), ("Hill Giant", "giant")], checkpoint=True
            )
            action, _ = self._pending_choice_action(game, "A")
            self.assertIsNotNone(action)
            res = game.act("pilot:A", {"action_id": action["id"], "cards": [bears.ref, giant.ref]})
            self.assertTrue(res.ok, res.summary)
            self.resolve(game)
            self.assertEqual(2, len(game.state.players["A"].zones["hand"]))
            self.assertEqual(2, len(self._elemental_tokens(game, "A")))
            self.replay(game, load=True)

    def test_fam_tail_p1_pyro_etb_two_lands_zero_tokens(self):
        with self._using_extended():
            game, _pyro, (p1, p2) = self._cast_pyro_to_choice(
                71301403, [("Plains", "p1"), ("Swamp", "p2")]
            )
            action, _ = self._pending_choice_action(game, "A")
            self.assertIsNotNone(action)
            res = game.act("pilot:A", {"action_id": action["id"], "cards": [p1.ref, p2.ref]})
            self.assertTrue(res.ok, res.summary)
            self.resolve(game)
            self.assertEqual(2, len(game.state.players["A"].zones["hand"]))
            self.assertEqual(0, len(self._elemental_tokens(game, "A")))

    def test_fam_tail_p1_pyro_etb_one_card_mandatory_discard(self):
        with self._using_extended():
            game, _pyro, (bears,) = self._cast_pyro_to_choice(
                71301404, [("Grizzly Bears", "bears")]
            )
            action, _ = self._pending_choice_action(game, "A")
            self.assertIsNotNone(action)
            res = game.act("pilot:A", {"action_id": action["id"], "cards": [bears.ref]})
            self.assertTrue(res.ok, res.summary)
            self.resolve(game)
            self.assertEqual("graveyard", game.state.cards[bears.object_id].zone)
            self.assertEqual(2, len(game.state.players["A"].zones["hand"]))
            self.assertEqual(1, len(self._elemental_tokens(game, "A")))

    def test_fam_tail_p1_pyro_etb_empty_hand_auto_continues(self):
        with self._using_extended():
            game, _pyro, _ = self._cast_pyro_to_choice(71301405, [])
            action, _ = self._pending_choice_action(game, "A")
            self.assertIsNone(action)
            self.resolve(game)
            self.assertEqual(2, len(game.state.players["A"].zones["hand"]))
            self.assertEqual(0, len(self._elemental_tokens(game, "A")))

    def test_fam_tail_p1_pyro_rejects_under_discard(self):
        with self._using_extended():
            game, _pyro, (bears, _plains) = self._cast_pyro_to_choice(
                71301406, [("Grizzly Bears", "bears"), ("Plains", "plains")]
            )
            action, _ = self._pending_choice_action(game, "A")
            self.assertIsNotNone(action)
            res = game.act("pilot:A", {"action_id": action["id"], "cards": [bears.ref]})
            self.assertFalse(res.ok)

    def test_fam_tail_p1_pyro_graveyard_exile_creates_two_elementals(self):
        with self._using_extended():
            game = self.session(71301407)
            game.state.config.semantic_policy = "trusted_only"
            pyro = self.add(game.engine, "Seasoned Pyromancer", seat="A", zone="graveyard", ref="pyro")
            self.assert_closed(game, pyro)
            self.prepare(game, actor="A", active="A", mana={"C": 3, "R": 2})
            self.checkpoint(game)
            actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            offer = next((a for a in actions if str(a.get("id", "")).startswith(f"activate:{pyro.ref}:")), None)
            self.assertIsNotNone(offer, actions)
            res = game.act("pilot:A", {"action_id": offer["id"]})
            self.assertTrue(res.ok, res.summary)
            self.resolve(game)
            self.assertEqual("exile", game.state.cards[pyro.object_id].zone)
            self.assertEqual(2, len(self._elemental_tokens(game, "A")))
            self.replay(game, load=True)
