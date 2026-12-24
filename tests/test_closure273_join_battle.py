import unittest
from types import SimpleNamespace

from quorune.combat_relationship_state import (
    AttackDeclarationAssignment as Attack, BlockDeclarationAssignment as Block,
    CombatCounts, CombatRelationshipStateError, attacking_player_candidates,
    commit_attack_declaration, commit_block_declaration, remove_combat_relationships,
    reselect_attack,
)
from quorune.engine import CommanderEngine
from quorune.model import CombatState
from quorune.rules.team_combat import TeamCombat
from quorune.selection.targeting import _target_group_combat_state_matches


class BattleConnections(unittest.TestCase):
    def setUp(self):
        self.active_seats = tuple("ABCD")
        self.cards = {}
        self.state = SimpleNamespace(combat=CombatState(), players=dict.fromkeys("ABCD"),
                                     active_player="A", cards=self.cards)
        for oid, seat in zip("xywz", "AABC"):
            self.cards[oid] = SimpleNamespace(
                object_id=oid, logical_object_id=oid+"@1", ref=oid, zone="battlefield",
                phased_out=False, attacking=None, blocking=None, controller=seat,
                types={"creature"}, battle_protector="B",
            )
        self.w = self.cards["w"]

    def _effective_type_parts(self, card):
        return card.types, set(), set()

    def _type_parts(self, type_line):
        return {t.casefold() for t in type_line.split()}, set(), set()

    def _effective_card_data(self, card):
        return {"type_line": " ".join(sorted(t.title() for t in card.types))}

    def _remove_object_from_combat(self, card, *, reason):
        remove_combat_relationships(self.state.combat, card.object_id)
        card.blocking = card.attacking = None
        return True

    def _attack_target_details(self, seat, target):
        if target == "w":
            return Attack("x", "w", "battle", self.w.battle_protector, "w@1").target_context
        return Attack("x", target, "player", target).target_context

    def _combat_damage_target_exists(self, target, *, attacker_id):
        return CommanderEngine._combat_damage_target_exists(self, target, attacker_id=attacker_id)

    def declare(self, *attacks, controller="A"):
        return commit_attack_declaration(self.state.combat, self.cards, controller=controller,
                                         assignments=attacks, capture_declared_players=True)

    def stabilize(self):
        CommanderEngine._remove_invalid_combat_objects(self)
        self.state.combat = CombatState.from_dict(self.state.combat.to_dict())
        return self._combat_damage_target_exists("w", attacker_id="x")

    def test_battle_loss_is_final(self):
        for field, value in (("controller", "C"), ("battle_protector", "D"), ("phased_out", True)):
            self.setUp()
            self.w.types = {"battle"}
            self.declare(Attack("x", "w", "battle", "B", "w@1"))
            self.assertTrue(self.stabilize())
            old = getattr(self.w, field)
            setattr(self.w, field, value)
            self.assertFalse(self.stabilize())
            setattr(self.w, field, old)
            self.assertFalse(self.stabilize())
            self.assertEqual("B", CommanderEngine._defending_player_for_attacker(self, "x", "w"))

    def test_independent_walker_blocker(self):
        for remaining in ({"creature"}, {"planeswalker"}, set()):
            self.setUp()
            self.w.types.add("planeswalker")
            self.declare(Attack("x", "w", "planeswalker", "B", "w@1"))
            commit_block_declaration(self.state.combat, self.cards, controller="B",
                                     assignments=(Block("w", "x"),))
            self.w.types = remaining
            self.assertEqual("planeswalker" in remaining, self.stabilize())
            self.assertEqual("creature" in remaining, self.w.blocking == "x")
            self.w.types = {"creature", "planeswalker"}
            self.assertEqual("planeswalker" in remaining, self.stabilize())

    def test_dual_type_loss(self):
        for owner, types, expected in (("B", {"planeswalker"}, True), ("C", {"planeswalker"}, False),
                                       ("C", {"battle"}, True), ("B", set(), False)):
            self.setUp()
            self.w.controller = owner
            self.w.types = {"battle", "planeswalker"}
            self.declare(Attack("x", "w", "battle", "B", "w@1"))
            self.assertTrue(self.stabilize())
            self.w.types = types
            self.assertEqual(expected, self.stabilize())

    def matches(self, oid, predicate):
        group = SimpleNamespace(combat_state=predicate, attacking=None, blocking=None)
        return _target_group_combat_state_matches(group, card=self.cards[oid], actor="B",
            source_ref=None, cards=self.cards, combat=self.state.combat, step="declare_blockers", host=self)

    def test_live_and_declared(self):
        attacks = self.declare(Attack("x", "B", "player", "B"), Attack("y", "C", "player", "C"))
        blocks = commit_block_declaration(self.state.combat, self.cards, controller="B",
                                          assignments=(Block("w", "x"), Block("w", "y")))
        self.assertTrue(self.matches("w", "blocking_alone"))
        self.assertTrue(self.matches("x", "attacking_actor_alone"))
        self.assertFalse(self.matches("y", "attacking_actor_alone"))
        reselect_attack(self, Attack("y", "B", "player", "B"), actor="D", effect_controller="D",
                        attacker_logical_id="y@1")
        self.assertFalse(self.matches("x", "attacking_actor_alone"))
        commit_block_declaration(self.state.combat, self.cards, controller="C", assignments=(Block("z", "x"),))
        self.assertFalse(self.matches("w", "blocking_alone"))
        self.assertEqual(CombatCounts(2, 1, (("B", 1), ("C", 1))), CombatCounts.from_assignments(attacks, blocks))

    def test_removed_defenders(self):
        self.declare(Attack("x", "w", "battle", "B", "w@1"), Attack("y", "C", "player", "C"))
        for oid, target, defender in (("x", "w", "B"), ("y", "C", "C")):
            self._remove_object_from_combat(self.cards[oid], reason="removed")
            self.state.combat = CombatState.from_dict(self.state.combat.to_dict())
            self.assertEqual(defender, CommanderEngine._defending_player_for_attacker(self, oid, target))
            self.cards[oid].logical_object_id += "2"
            self.assertIsNone(CommanderEngine._defending_player_for_attacker(self, oid, target))

    def test_shared_block_candidates(self):
        team = TeamCombat(("A", "D"), ("B", "C"), True)
        self.cards["y"].controller = "D"
        self.declare(Attack("x", "B", "player", "B"), Attack("y", "C", "player", "C"), controller=team)
        commit_block_declaration(self.state.combat, self.cards, controller=team,
                                 assignments=(Block("w", "x"), Block("w", "y"), Block("z", "y")))
        self.assertEqual(("A", "D"), attacking_player_candidates(self, self.w))
        self.assertEqual(("D",), attacking_player_candidates(self, self.cards["z"]))

    def test_redirect_atomicity(self):
        self.declare(Attack("x", "B", "player", "B"))
        combat = self.state.combat
        combat.blockers["x"] = []
        self.w.types = {"battle"}
        choice = Attack("x", "w", "battle", "C", "w@1")
        self.w.battle_protector = "C"
        before = combat.to_dict()
        for who, target in (("B", choice), ("D", Attack("x", "w", "battle", "C", "w@2")),
                            ("D", Attack("x", "A", "player", "A"))):
            with self.assertRaises(CombatRelationshipStateError):
                reselect_attack(self, target, actor=who, effect_controller="D", attacker_logical_id="x@1")
            self.assertEqual(before, combat.to_dict())
        reselect_attack(self, choice, actor="D", effect_controller="D", attacker_logical_id="x@1")
        self.assertEqual("w", self.cards["x"].attacking)
        self.assertEqual({"x": []}, combat.blockers)
        self.assertEqual(("B",), combat.declared_player_attacks.players)
