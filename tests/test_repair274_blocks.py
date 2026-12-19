import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from tests import test_impl241_02 as entry
from quorune.block_transitions import BlockCounterparts, BlockTransitionError
from quorune.block_transition_engine_adapter import commit_engine_block_declaration
from quorune.combat_constraints import DeclarationProblem, DeclarationRequirement, DeclarationRestriction
from quorune.combat_evasion import CombatantEvasionCharacteristics, combat_evasion_verdict
from quorune.declaration_costs import DeclarationCost, lock_declaration_payment
from quorune.errors import GameRuleError


class BlockChecks(InheritedNativeFixture, unittest.TestCase):
    setUp = entry.CombatEntryTests.setUp
    token = entry.CombatEntryTests.token
    put = entry.CombatEntryTests.put

    def test_evasion(self):
        def snapshot(*keywords):
            return CombatantEvasionCharacteristics(
                frozenset(keywords), frozenset(), frozenset({"creature"}), 2)
        attacker = snapshot("flying", "shadow")
        for terms in (("reach",), ("shadow",), ("flying",)):
            self.assertFalse(combat_evasion_verdict(attacker, snapshot(*terms), frozenset()).allowed)
        self.assertTrue(combat_evasion_verdict(
            attacker, snapshot("reach", "shadow"), frozenset()).allowed)
        card = self.token("A", attacking="B")
        blocker = self.token("B")
        commit_engine_block_declaration(self.engine, controller="B", chosen=((blocker, card),))
        self.assertFalse(combat_evasion_verdict(attacker, snapshot("reach"), frozenset()).allowed)
        self.assertEqual([blocker.object_id], self.combat.blockers[card.object_id])

    def test_menace(self):
        for taxed in (False, True, False):
            problem = DeclarationProblem(
                domains={"must": ("a",), "helper": ("a",)},
                requirements=(DeclarationRequirement("must-block", "choose", variable="must"),),
                restrictions=(DeclarationRestriction("menace", "minimum_option_uses",
                                                      option="a", count=2, when_used=True),),
                costed_options=frozenset({("helper", "a")}) if taxed else frozenset(),
            )
            self.assertEqual(taxed, problem.evaluate({}).legal)
            self.assertFalse(problem.evaluate({"must": "a"}).legal)
            self.assertTrue(problem.evaluate({"must": "a", "helper": "a"}).legal)

    def test_lock(self):
        source = self.token("A")
        costs = [DeclarationCost(key, key, "a", "B", (("U", amount),), source=source.ref)
                 for key, amount in (("chosen", 1), ("unused", 2))]
        selected = {"chosen": "a"}
        with self.assertRaises(GameRuleError):
            lock_declaration_payment(costs, selected, payer="C")
        due, locked, _, _ = lock_declaration_payment(costs, selected, payer="B")
        self.engine.move_card(source.object_id, "exile", log=False)
        costs.clear()
        selected.clear()
        self.assertEqual(1, due["U"])
        self.assertEqual(("chosen",), tuple(cost.cost_id for cost in locked))

    def test_threshold(self):
        groups = {"a": ["x", "y", "z"], "b": ["x"]}
        before = BlockCounterparts.capture(groups)
        groups["a"].pop()
        after = BlockCounterparts.capture(groups)
        self.assertEqual(2, after.total("x"))
        self.assertEqual(("a",), after.changed_matches(before, 2, at_least=False))
        self.assertEqual((), after.changed_matches(after, 2, at_least=True))
        groups["a"].pop()
        self.assertEqual((), BlockCounterparts.capture(groups).changed_matches(before, 2, at_least=False))
        with self.assertRaises(BlockTransitionError):
            after.changed_matches(before, True, at_least=False)

    def test_repair274_blocks_BlockChecks_entry(self):
        attacker = self.token("A", attacking="B")
        first, second, wrong = self.token("B"), self.token("B"), self.token("C")
        self.assertEqual((), self.put(attacker, wrong))
        with patch.object(self.engine, "_dispatch_semantic_event",
                          wraps=self.engine._dispatch_semantic_event) as events:
            self.assertEqual(1, len(self.put(attacker, first)))
            self.assertEqual(1, len(self.put(attacker, second)))
            self.assertEqual((), self.put(attacker, second))
        calls = events.call_args_list
        self.assertNotIn("creature.blocks", [call.args[0] for call in calls])
        self.assertEqual([1, 2], [call.args[1]["block_counterpart_count"]
                                  for call in calls if call.args[0] == "creature.becomes_blocked_by"])
