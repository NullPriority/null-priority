"""CR 508.7. Change the current attack without another declaration."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
import test_attacking_card_entry as entry
from quorune.attack_reselection import ReselectAttackIntent, commit_reselection
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.attacking_card_entry import AttackingEntryRecipient
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class ReselectionTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = entry.AttackingCardEntryNativeTests.session
    add = entry.AttackingCardEntryNativeTests.add
    prepare = entry.AttackingCardEntryNativeTests.prepare
    checkpoint = entry.AttackingCardEntryNativeTests.checkpoint
    replay = entry.AttackingCardEntryNativeTests.replay
    resolve = entry.AttackingCardEntryNativeTests.resolve
    cast = entry.AttackingCardEntryNativeTests.cast
    assert_closed = entry.AttackingCardEntryNativeTests.assert_closed
    native_until = entry.AttackingCardEntryNativeTests.native_until
    until = entry.AttackingCardEntryNativeTests.until
    attack_with = entry.AttackingCardEntryNativeTests.attack_with
    declare_attackers = entry.AttackingCardEntryNativeTests.declare_attackers

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        path = Path(cls.temp.name) / "reselection.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json",
                                ROOT / "tests/fixtures/precons-finish-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Reselection", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temp.cleanup()

    def test_reselection_flash_rollback_and_replay(self):
        for option in ("C", "decline"):
            game = self.session(508701)
            attacker, = self.attack_with(game, "Generic Bound Body")
            artifact = self.add(game.engine, "Misleading Signpost", seat="B", zone="hand")
            self.assert_closed(game, artifact)
            self.prepare(game)
            self.declare_attackers(game, {attacker.ref: "B"})
            game.state.players["B"].mana_pool.update({"U": 3})
            self.assertNotIn(artifact.ref, json.dumps(game.packet("pilot:D", full=True)))
            self.checkpoint(game)
            self.cast(game, "B", artifact)
            self.assertEqual("semantic.target", self.resolve(game).kind)
            target = {"action_id": "choose", "targets": [attacker.ref]}
            self.assertTrue(game.act("pilot:B", target).ok)
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            game = self.replay(game, load=True)
            before = authoritative_state_hash(game.state)
            for seat, recipient in (("A", "C"), ("B", "A")):
                self.assertFalse(game.act("pilot:" + seat, {"action_id": "choose", "choice": recipient}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
            history = game.state.combat.declared_player_attacks
            self.assertTrue(game.act("pilot:B", {"action_id": "choose", "choice": option}).ok)
            expected = "B" if option == "decline" else "C"
            self.assertEqual(expected, game.state.cards[attacker.object_id].attacking)
            self.assertEqual(expected, game.state.combat.attackers[attacker.object_id])
            self.assertEqual(expected, game.state.combat.attack_target_context[attacker.object_id]["defending_player"])
            self.assertEqual(history, game.state.combat.declared_player_attacks)
            self.replay(game)

    def test_reselection_outside_step_and_stale_identity(self):
        game = self.session(508702)
        attacker, = self.attack_with(game, "Generic Bound Body")
        artifact = self.add(game.engine, "Misleading Signpost", zone="hand")
        scenario.prepare_checkpoint(self, game, mana={"U": 3})
        self.cast(game, "A", artifact)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[artifact.object_id].zone)
        self.declare_attackers(game, {attacker.ref: "B"})
        before = authoritative_state_hash(game.state)
        for identity, recipient in (("stale", AttackingEntryRecipient("C", None)),
                                    (attacker.logical_object_id, AttackingEntryRecipient("C", "stale"))):
            with self.assertRaises(GameRuleError):
                commit_reselection(game.engine, ReselectAttackIntent("A", attacker.object_id, identity, recipient))
            self.assertEqual(before, authoritative_state_hash(game.state))
        self.replay(game)

    def test_reselection_withdrawal_and_mutation(self):
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import build_index, discover_tests

        card = self.db.lookup("Misleading Signpost")
        def compile_card(record, registry):
            return compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")
        ir = compile_card(card, self.registry)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        near = replace(card, oracle_text=card.oracle_text.replace("declare attackers", "declare blockers"))
        self.assertNotEqual("exact", compile_card(near, self.registry).status)
        with patch("quorune.compiler.attack_reselection.reselection_node", return_value=None):
            self.assertNotEqual("exact", compile_card(card, self.registry).status)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        row = next(r for r in raw["capabilities"] if r["id"] == "combat.attack.defender")
        row.update(status="blocked", blockers=["withdrawn for reselection"])
        registry = CapabilityRegistry(raw)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        evidence = build_index(registry_value=raw, declaration_source=declarations,
                               discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(evidence, registry=registry))
        self.assertNotEqual("exact", compile_card(card, registry).status)


class TargetedReselectionTests(unittest.TestCase):
    """The optional reroutes are scoped to announced, still-legal targets."""

    register_fixture_cards_on_add = True
    session = ReselectionTests.session
    add = ReselectionTests.add
    prepare = ReselectionTests.prepare
    checkpoint = ReselectionTests.checkpoint
    replay = ReselectionTests.replay
    resolve = ReselectionTests.resolve
    cast = ReselectionTests.cast
    assert_closed = ReselectionTests.assert_closed
    native_until = ReselectionTests.native_until
    until = ReselectionTests.until
    attack_with = ReselectionTests.attack_with
    declare_attackers = ReselectionTests.declare_attackers

    @classmethod
    def setUpClass(cls):
        from common import resolve_pinned_card_db

        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Retarget", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_selected_attackers_only(self):
        for remove in (False, True):
            with self.subTest(remove=remove):
                game = self.session(508703)
                first, second, untouched = self.attack_with(game, *["Grizzly Bears"] * 3)
                source = self.add(game.engine, "Tuvok, Chief Tactical Officer", seat="B", zone="hand")
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                self.assert_closed(game, source)
                self.prepare(game)
                self.declare_attackers(game, {a.ref: "B" for a in (first, second, untouched)})
                game.state.players["B"].mana_pool["U"] = 4
                self.checkpoint(game)
                self.cast(game, "B", source)
                self.assertEqual("semantic.target", self.resolve(game).kind)
                answer = game.act("pilot:B", {"action_id": "choose", "targets": [first.ref, second.ref]})
                self.assertTrue(answer.ok, answer.summary)
                if remove:
                    self.cast(game, "B", bounce, [first.ref])
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                if remove:
                    self.assertEqual("hand", game.state.cards[first.object_id].zone)
                for attacker in ([second] if remove else [first, second]):
                    self.assertEqual(attacker.ref, game.packet("pilot:B", full=True)["decision"]["ctx"]["attacker"])
                    answer = game.act("pilot:B", {"action_id": "choose", "choice": "C"})
                    self.assertTrue(answer.ok, answer.summary)
                    self.assertEqual("C", game.state.cards[attacker.object_id].attacking)
                self.assertEqual("B", game.state.cards[untouched.object_id].attacking)
                self.assertEqual("priority", game.state.pending_decision.kind)
                self.replay(game, load=True)

    def test_entry_outside_declare_attackers(self):
        game = self.session(508704)
        source = self.add(game.engine, "Tuvok, Chief Tactical Officer", zone="hand")
        scenario.prepare_checkpoint(self, game, mana={"U": 3})
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)
