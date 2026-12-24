import unittest
from tests import test_closure273_join_battle as battle
from tests import test_combat_declaration_costs as costs
from quorune.engine import CommanderEngine
from quorune.model import CombatState
from quorune.combat_relationship_state import (
    AttackDeclarationAssignment as Attack, CombatCounts, commit_attack_declaration,
)


class AttackRepairs(unittest.TestCase):
    def setUp(self):
        self.host = battle.BattleConnections()
        self.host.setUp()

    def test_dual_protector_change_and_role_loss(self):
        host = self.host
        host.w.types = {"planeswalker", "battle"}
        host.declare(Attack("x", "w", "battle", "B", "w@1"))
        self.assertTrue(host.stabilize())
        host.w.types = {"planeswalker"}
        host.w.battle_protector = "D"
        self.assertFalse(host.stabilize())
        host.w.battle_protector = "B"
        self.assertFalse(host.stabilize())
        self.assertEqual(1, CombatCounts.live(host.state.combat).attackers)

    def test_split_defenders_and_entry(self):
        host = self.host
        host.w.types = host.cards["z"].types = {"battle"}
        host.cards["z"].battle_protector = "D"
        first = host.declare(Attack("x", "w", "battle", "B", "w@1"))
        combat = host.state.combat
        commit_attack_declaration(combat, host.cards, controller="A", preserve_bands=True,
                                  assignments=(Attack("y", "z", "battle", "D", "z@1"),))
        host.state.combat = CombatState.from_dict(combat.to_dict())
        self.assertEqual(1, CombatCounts.from_assignments(first, ()).attackers)
        self.assertEqual(2, CombatCounts.live(host.state.combat).attackers)
        lookup = CommanderEngine._defending_player_for_attacker
        self.assertEqual("B", lookup(host, "x", "w"))
        self.assertEqual("D", lookup(host, "y", "z"))
        self.assertIsNone(lookup(host, "y", "w"))


class AttackHistory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = costs.load_assets()
        cls.addClassCleanup(cls.db.close)

    def test_goad_each_combat_and_snapshot(self):
        fixture = costs.CombatDeclarationCostTests
        session = fixture.make_combat_session(self, 508010803)
        engine = session.engine
        card = fixture.creature(engine, "A", "Required", keywords=("Haste",))
        fixture.creature(engine, "A", "Optional", keywords=("Haste",))
        engine.apply_effect({"op": "goad", "card": card.ref}, actor="B")
        for _ in range(2):
            engine.state.combat = CombatState()
            problem = engine._attack_declaration_problem("A")
            self.assertEqual(2, problem.evaluate({}).maximum)
            self.assertEqual(2, len(problem.evaluate({card.ref: "C"}).satisfied))
        engine._issue_attackers()
        self.assertFalse(session.act("pilot:A", {"a": "attack", "atk": {}}).ok)
        result = session.act("pilot:A", {"a": "attack", "atk": {card.ref: "C"}})
        self.assertTrue(result.ok, result.summary)
        event = next(row for row in session.state.events if row.code == "combat.attack")
        self.assertEqual([card.ref], event.details["required_attackers"])
