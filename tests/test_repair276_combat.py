import unittest
from types import SimpleNamespace
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from tests import test_impl241_02 as entry
from quorune.combat_damage_sequence import CombatDamageAssignmentSequence
from quorune.combat_relationship_state import (
    AttackDeclarationAssignment, CombatRelationshipStateError, reselect_attack,
)
from quorune.declaration_costs import DeclarationCost
from quorune.errors import GameRuleError
from quorune.rules.opponent_block_control import _restore_payment
from quorune.rules.team_combat import TeamCombat
from quorune.rules.attacking_card_entry import (
    AttackingEntryRecipient, commit_attacking_entry, existing_attacker_choice,
)


class CombatRepair(InheritedNativeFixture, unittest.TestCase):
    setUp = entry.CombatEntryTests.setUp
    token = entry.CombatEntryTests.token
    put = entry.CombatEntryTests.put

    def test_order(self):
        sides = TeamCombat(("A", "C"), ("B", "D"), True)
        self.assertEqual(("C", "A", "D", "B"), sides.damage_order(("C", "D", "A", "B")))
        self.assertEqual(("C", "D"), sides.damage_order(("D", "C")))
        self.assertTrue(TeamCombat(("A",), ("B", "C", "D"), True).valid_groups())
        for actors in (("C", "C"), ("A", "X")):
            with self.assertRaises(GameRuleError):
                sides.damage_order(actors)
        with patch("quorune.engine.current_combat_damage_snapshot",
                   return_value=SimpleNamespace(shared_combat=sides)), patch(
                "quorune.engine.current_combat_damage_actors", return_value=("A", "B", "C")):
            for actors in (("A", "B", "C"), ("B", "C"), ("A", "B")):
                sequence = CombatDamageAssignmentSequence(actors=actors)
                decision = SimpleNamespace(actors=[actors[0]],
                    continuation={"combat_damage_sequence": sequence.to_dict()})
                with self.assertRaisesRegex(GameRuleError, "order became stale"):
                    self.engine._complete_combat_damage(decision)

    def test_cost(self):
        frame = {"blocks": {"blocker": ["x", "y"]}}
        row = DeclarationCost("tax", "blocker", "y", "B", (("W", 1),)).to_dict()
        quote = {"costs": [row], "requirements": {"W": 1}}
        plan = _restore_payment("B", frame, quote)
        row["mana"]["W"] = 3
        self.assertEqual(1, dict(plan.mana)["W"])
        for invalid in (None, quote, dict(quote, costs=[]), dict(quote, requirements={"W": True})):
            with self.assertRaises(GameRuleError):
                _restore_payment("B", frame, invalid)

    def test_target(self):
        card = self.token("A")
        walker = self.token("C", line="Token Planeswalker")
        fixed = AttackingEntryRecipient(walker.ref, walker.logical_object_id)
        self.assertEqual(existing_attacker_choice(card, fixed, None),
                         existing_attacker_choice(card, None, fixed))
        walker.phased_out = True
        commit_attacking_entry(self.engine, card, fixed)
        self.assertIsNone(card.attacking)
        walker.phased_out = False
        commit_attacking_entry(self.engine, card, fixed)
        self.assertEqual(walker.ref, card.attacking)
        self.assertEqual("C", self.engine._defending_player_for_attacker(card.object_id, walker.ref))
        self.assertIsNone(self.engine._defending_player_for_attacker(card.object_id, "B"))

    def test_repair276_combat_CombatRepair_redirect(self):
        card = self.token("A", attacking="B")
        self.put(card, self.token("B"))
        oid = card.object_id
        choice = AttackDeclarationAssignment(oid, "C", "player", "C")
        before = self.combat.to_dict()
        def apply():
            reselect_attack(self.engine, choice, actor="D", effect_controller="D",
                            attacker_logical_id=card.logical_object_id)
        self.combat.last_attacks[oid]["attacker"] = "stale"
        with self.assertRaises(CombatRelationshipStateError):
            apply()
        self.combat.last_attacks[oid]["attacker"] = card.logical_object_id
        self.assertEqual(before, self.combat.to_dict())
        with patch.object(self.engine, "_attack_declaration_components", side_effect=AssertionError):
            apply()
        self.assertEqual("C", card.attacking)
        self.assertIn(oid, self.combat.blockers)

    def test_count(self):
        attack = self.token("A", attacking="B")
        blockers = [self.token("B") for _ in range(3)]
        self.put(attack, *blockers)
        with patch.object(self.engine, "_dispatch_semantic_event", return_value=[]) as events:
            blockers[0].phased_out = True
            self.engine._remove_invalid_combat_objects()
            self.engine._remove_invalid_combat_objects()
            changed = [call.args[1] for call in events.call_args_list
                       if call.args[0] == "creature.block_count_changed"]
            self.assertEqual([(3, 2)], [(event["previous_block_counterpart_count"],
                                          event["block_counterpart_count"]) for event in changed])

    def test_block_priority(self):
        calls = []
        with patch("quorune.engine.block_triggers.enqueue_block_transition_triggers",
                   side_effect=lambda host: calls.append(("triggers", host.state.combat.blockers_declared))), \
             patch.object(self.engine, "_grant_priority", side_effect=lambda seat: calls.append(("priority", seat))):
            self.engine._issue_next_blocker()
        self.assertEqual([("triggers", True), ("priority", "A")], calls)
