"""Direct declarations, CR 508.3 and CR 608.2h."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document
import json
import tempfile
import unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
import test_attached_player_attack_tokens as helpers
from quorune.compiler.fixed_public_action_event_bindings import direct_player_attack_binding_spec
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry
from scripts.build_test_database import build_fixture_database


class AttachedDefenderTests(InheritedNativeFixture, unittest.TestCase):
    declare = helpers.AttachedPlayerAttackTokenNativeTests.declare
    ready_attackers = helpers.AttachedPlayerAttackTokenNativeTests.ready_attackers

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "attached.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / name for name in (
            "bound-effect-program-cards.json", "per-opponent-attacking-token-cards.json",
            "additional-draw-step-cards.json", "curse-of-opulence-cards.json",
            "event-creature-controller-result-cards.json", "precons-wave3-cards.json",
        )], path)
        cls.db = helpers.CardDatabase(path)
        cls.registry = helpers.load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = helpers.DeckDefinition("Attack", [
            helpers.DeckEntry(commander, 1, "commander"), helpers.DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def attack(self, name, color, *, wrong=False):
        game = self.session(5083205)
        aura = self.add(game.engine, name, zone="hand")
        first, second, other = self.ready_attackers(game, "B", 3)
        walker = self.add(game.engine, "Jace Beleren", seat="C")
        walker.counters["loyalty"] = 3
        scenario.prepare_checkpoint(self, game, aura, mana={color: 1, "C": 2})
        self.cast_for(game, "A", aura, ["C"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("player:C", game.state.cards[aura.object_id].attached_to)
        life = game.state.players["B"].life
        defender = "D" if wrong else "C"
        self.declare(game, "B", [(first, defender), (second, defender if color == "U" else "D"),
                                 (other, walker.ref)])
        self.assertEqual(int(not wrong), self.trigger_count(game, aura))
        return game, first, second, life

    def test_predation(self):
        game, first, second, _ = self.attack("Curse of Predation", "G")
        self.resolve_top(game)
        self.assertEqual(1, game.state.cards[first.object_id].counters["+1/+1"])
        self.assertFalse(game.state.cards[second.object_id].counters.get("+1/+1"))
        self.replay(game, load=True)

    def test_forsaken(self):
        game, _, _, life = self.attack("Curse of the Forsaken", "W")
        self.resolve_top(game)
        self.assertEqual(life + 1, game.state.players["B"].life)
        self.assertEqual(life, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_inertia(self):
        game, first, _, _ = self.attack("Curse of Inertia", "U")
        self.assertEqual("A", game.state.stack[-1].controller)
        for command in ({"action_id": "choose", "targets": [first.ref]},
                        {"action_id": "choose", "choice": "untap"}):
            self.assertEqual(["B"], list(game.state.pending_decision.actors))
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:A", command).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            accepted = game.act("pilot:B", command)
            self.assertTrue(accepted.ok, accepted.summary)
            self.resolve(game)
        self.assertFalse(game.state.cards[first.object_id].tapped)
        self.replay(game, load=True)

    def test_wrong_defender_mutation_and_withdrawal(self):
        for name, color, cap in (("Curse of Predation", "G", "counter.producer.fixed_event_object"),
                                 ("Curse of the Forsaken", "W", "resolution.event_player.fixed_result"),
                                 ("Curse of Inertia", "U", "permanent.tap_state.optional_choice")):
            with self.subTest(name=name):
                game, *_ = self.attack(name, color, wrong=True)
                self.replay(game, load=True)
                card = self.db.lookup(name)
                text = card.oracle_text.splitlines()[-1]
                self.assertIsNone(direct_player_attack_binding_spec(text + " Draw a card."))
                raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
                row = next(row for row in raw["capabilities"] if row["id"] == cap)
                row.update(status="blocked", blockers=["Authority withdrawn"])
                registry = CapabilityRegistry(raw)
                registry.mark_evidence_verified(self.registry.evidence_fingerprint)
                result = compile_oracle_card(card, capability_registry=registry, capability_profile="commander_review")
                self.assertNotEqual("exact", result.status)
                self.assertIn(cap, str(result.material_residuals))
