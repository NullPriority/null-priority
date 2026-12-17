"""Battle protector repair must use the same subtype predicate as entry."""
import unittest

from common import load_assets
from quorune.errors import GameRuleError
import test_state_based_actions as sba


class BattleRepair(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.prepared_rules_by_players = {}
        cls.addClassCleanup(cls.db.close)

    make_engine = sba.StateBasedActionEngineTests.make_engine
    card = staticmethod(sba.StateBasedActionEngineTests.card)

    def setUp(self):
        self.engine = self.make_engine(273001)
        ref = self.engine.create_token(
            "A", name="Border Watch", battle_protector="B",
            characteristics={"type_line": "Token Battle â€” Siege", "defense": "3"},
        )[0]
        self.battle = self.card(self.engine, ref)

    def become(self, line):
        self.battle.annotations["copy_overrides"] = {
            "name": "Watch", "type_line": line, "defense": "3",
            "power": "2", "toughness": "3",
        }

    def test_creature_types_do_not_force_a_protector_choice(self):
        self.become("Battle Creature â€” Human Soldier")
        self.assertEqual("changed", self.engine._repair_battle_protectors())
        self.assertEqual("A", self.battle.battle_protector)
        self.assertIsNone(self.engine.state.pending_decision)
        self.assertIsNone(self.engine._repair_battle_protectors())

    def test_unknown_type_alongside_siege_cannot_bypass_validation(self):
        self.become("Battle â€” Siege UnknownBattleType")
        with self.assertRaisesRegex(GameRuleError, "protector predicate"):
            self.engine._repair_battle_protectors()
        self.assertEqual("B", self.battle.battle_protector)
        self.assertIsNone(self.engine.state.pending_decision)

    def test_attack_defers_absence_but_not_live_illegal_protector(self):
        self.become("Battle Creature â€” Siege Soldier")
        self.engine.state.combat.attackers["attacker"] = self.battle.ref
        self.battle.battle_protector = None
        self.assertIsNone(self.engine._repair_battle_protectors())
        self.battle.battle_protector = "A"
        self.assertEqual("waiting", self.engine._repair_battle_protectors())
        decision = self.engine.state.pending_decision
        self.assertEqual(["B", "C", "D"], decision.payload_by_actor["A"]["protectors"])
