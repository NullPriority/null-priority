"""Tectonic Giant uses the original attack and opposing spell announcements."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.target_announcements import ATTACK_OR_OPPONENT_SPELL_TARGET_MODAL_CAPABILITY
from scripts.build_test_database import build_fixture_database


class AttackOrOpponentSpellModalTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "attack-or-opponent-spell-modal.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/attack-or-opponent-spell-modal-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Attack or target", [DeckEntry(commander, 1, "commander"),
                                                       DeckEntry("Plains", 30)], [commander])

    def test_exact_native_modal_subscriptions(self):
        record = self.db.lookup("Tectonic Giant", fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = ir.faces[0].nodes
                self.assertIn(ATTACK_OR_OPPONENT_SPELL_TARGET_MODAL_CAPABILITY, node.capability_dependencies)
                mutant = replace(record, oracle_text=record.oracle_text.replace("an opponent controls", "you control"))
                self.assertNotEqual("exact", compile_oracle_card(mutant, **options).status)
                with patch("quorune.native_rules.native.native_attack_or_opponent_spell_target_modal_text", return_value=False):
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def choose_mode(self, game, mode):
        self.until(game, lambda state: state.state.pending_decision is not None
                   and state.state.pending_decision.kind == "semantic.target")
        command = {"action_id": "choose", "modes": [mode], "targets": []}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        outcome = game.act("pilot:A", command)
        self.assertTrue(outcome.ok, outcome.summary)

    def test_actual_attack_damages_each_opponent_but_own_spell_targeting_does_not_trigger(self):
        game = self.session(62947200)
        source = self.add(game.engine, "Tectonic Giant", ref="tectonic-attacker")
        source.acquired_control_turn_count = -1
        growth = self.add(game.engine, "Giant Growth", zone="hand", ref="tectonic-own-spell")
        self.assert_closed(game, source)
        self.prepare(game, mana={"G": 1})
        self.checkpoint(game)
        self.cast(game, "A", growth, [source.ref])
        self.assertEqual(0, self.trigger_count(game, source))
        self.resolve_top(game)
        self.attack(game, [(source, "B")])
        self.choose_mode(game, "mode_1")
        self.assertEqual(1, self.trigger_count(game, source))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual([40, 37, 37, 37], [game.state.players[seat].life for seat in "ABCD"])
        self.replay(game, load=True)

    def test_opponents_spell_gives_access_only_to_the_chosen_committed_exile(self):
        game = self.session(62947201)
        source = self.add(game.engine, "Tectonic Giant", ref="tectonic-target")
        growth = self.add(game.engine, "Giant Growth", seat="B", zone="hand", ref="tectonic-opponent-spell")
        lapsed = self.add(game.engine, "Mountain", zone="exile", ref="tectonic-outside-exile")
        unchosen = self.add(game.engine, "Plains", zone="library", ref="tectonic-unchosen")
        chosen = self.add(game.engine, "Mountain", zone="library", ref="tectonic-chosen")
        self.assert_closed(game, source)
        self.prepare(game)
        game.state.players["B"].mana_pool["G"] = 1
        self.checkpoint(game)
        self.cast_for(game, "B", growth, [source.ref])
        self.choose_mode(game, "mode_2")
        pending = self.resolve(game)
        self.assertIsNotNone(pending)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        choices = game.packet("pilot:A", full=True)["decision"]["ctx"]["objects"]
        self.assertEqual({chosen.ref, unchosen.ref}, {row["id"] for row in choices})
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "objects": [lapsed.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        outcome = game.act("pilot:A", {"action_id": "choose", "objects": [chosen.ref]})
        self.assertTrue(outcome.ok, outcome.summary)
        self.assertIsNone(self.resolve(game))
        for card in (chosen, unchosen):
            self.assertEqual("exile", game.state.cards[card.object_id].zone)
        permission = game.engine._temporary_play_permission("A", game.state.cards[chosen.object_id])
        self.assertEqual("until_end_of_next_turn", permission["duration"])
        self.assertIsNone(game.engine._temporary_play_permission("B", game.state.cards[chosen.object_id]))
        self.assertIsNone(game.engine._temporary_play_permission("A", game.state.cards[unchosen.object_id]))
        self.replay(game, load=True)
