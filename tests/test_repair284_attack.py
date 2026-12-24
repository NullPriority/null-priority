import unittest
from types import SimpleNamespace as Row
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from tests import test_impl241_02 as entry
from quorune.combat_relationship_state import AttackDeclarationAssignment, commit_attack_declaration
from quorune.errors import GameRuleError
from quorune.model import CombatState
from quorune.rules.attacking_card_entry import (
    AttackingEntryRecipient, apply_attacking_entry_move, attacking_card_entry_choice_facts,
    existing_attacker_choice, reselect_attacker_choice, validate_attacking_entry_choice,
)
from quorune.semantic_choices.attacking_card_entry import prepare_attacking_card_entry_choice


class AttackTests(InheritedNativeFixture, unittest.TestCase):
    setUp = entry.CombatEntryTests.setUp
    token = entry.CombatEntryTests.token

    def prepare(self, effect, actor):
        query = Row(active_seats=tuple("ABCD"), seats=tuple("ABCD"), objects=lambda **kw: (),
                    **attacking_card_entry_choice_facts(self.engine, actor, effect))
        return prepare_attacking_card_entry_choice(effect, Row(query=query, actor=actor))

    def test_repair284_attack_AttackTests_redirect(self):
        card = self.token("A")
        other = self.token("A")
        oid = card.object_id
        commit_attack_declaration(self.combat, self.state.cards, controller="A",
            assignments=(AttackDeclarationAssignment(oid, "B", "player", "B"),
                         AttackDeclarationAssignment(other.object_id, "B", "player", "B")),
            capture_declared_players=True)
        self.combat.blockers[oid] = []
        effect = reselect_attacker_choice(card, effect_controller="D")
        with self.assertRaises(ValueError):
            validate_attacking_entry_choice(effect, actor="D", compiled=True)
        choice = self.prepare(effect, "D")
        self.assertEqual(["B", "C", "D"], [row["id"] for row in choice["options"]])
        self.assertEqual(choice, self.prepare(effect, "D"))
        move, = choice["then_by_choice"]["C"]
        before = self.combat.to_dict()
        with self.assertRaises(GameRuleError):
            apply_attacking_entry_move(self.engine, move, actor="A", reason="effect")
        stale = dict(move, attacking_entry={"schema_version": 1,
                     "recipient": AttackingEntryRecipient("C", "wrong").to_dict()})
        with self.assertRaises(GameRuleError):
            apply_attacking_entry_move(self.engine, stale, actor="D", reason="effect")
        self.assertEqual(before, self.combat.to_dict())
        with patch.object(self.engine, "_attack_declaration_error", side_effect=AssertionError), \
                patch.object(self.engine, "_dispatch_semantic_event", side_effect=AssertionError):
            apply_attacking_entry_move(self.engine, move, actor="D", reason="effect")
        restored = CombatState.from_dict(self.combat.to_dict())
        self.assertEqual([], restored.blockers[oid])
        self.assertEqual(("B",), restored.declared_player_attacks.players)
        self.assertEqual("C", self.engine._defending_player_for_attacker(oid, "C"))
        self.assertEqual("B", self.engine._defending_player_for_attacker(other.object_id, "B"))

    def test_fixed(self):
        card = self.token("A")
        for pair in ((None, "B"), ("B", None)):
            parts = [AttackingEntryRecipient(ref, None) if ref else None for ref in pair]
            prepared = self.prepare(existing_attacker_choice(card, *parts), "A")
            self.assertIsNone(prepared.request)
            move, = prepared.auto_continue.prepend_effects
            self.assertEqual("B", move["attacking_entry"]["recipient"]["reference"])
        stale = dict(move, existing_identity="old")
        apply_attacking_entry_move(self.engine, stale, actor="A", reason="effect")
        self.assertFalse(self.combat.attackers)
        apply_attacking_entry_move(self.engine, move, actor="A", reason="effect")
        self.assertEqual("B", card.attacking)
        self.assertIsNone(self.combat.declared_player_attacks)
