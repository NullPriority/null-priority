import unittest

from inherited_composition_fixture import InheritedNativeFixture
from tests import test_repair286_attack as routed
from quorune.combat_relationship_state import AttackDeclarationAssignment, commit_attack_declaration
from quorune.errors import GameRuleError
from quorune.model import CombatState
from quorune.rules.attacking_card_entry import (
    AttackingEntryRecipient, existing_attacker_choice, reselect_attacker_choice,
)
from quorune.rules.variant_spec import Attack, Variant, VariantSpec
from quorune.turn_step_owner import TURN_STEPS


class CombatReach(InheritedNativeFixture, unittest.TestCase):
    setUp = routed.AttackChoices.setUp
    token = routed.AttackChoices.token
    prepare = routed.AttackChoices.prepare

    def limited(self):
        spec = VariantSpec.resolve(Variant.FREE_FOR_ALL, tuple("ABCD"), radius=1)
        self.state.config.multiplayer = spec
        self.state.influence_snapshot = spec.turn_start(spec.seats).influence

    def test_repair290_attack_CombatReach_opening(self):
        self.state.config.multiplayer = VariantSpec.resolve(
            Variant.FREE_FOR_ALL, tuple("ABCD"), attack=Attack.LEFT)
        self.combat.damage_sequence_id = "CD91"
        self.combat.defending_players = ["D"]
        self.state.phase_index = TURN_STEPS.index(("combat", "beginning_combat"))
        self.engine._enter_step()
        self.assertEqual(["B"], self.state.combat.defending_players)
        self.assertEqual(("B",), self.engine._combat_sides().defending)
        self.state.players["B"].in_game = False
        self.state.combat.defending_players.clear()
        self.state.combat = CombatState.from_dict(self.state.combat.to_dict())
        self.assertEqual((), self.engine._combat_sides().defending)
        self.state.step = "declare_attackers"
        self.assertEqual([], self.engine._combat_targets("A", self.engine._combat_sides())[2])

    def test_repair290_attack_CombatReach_fixed(self):
        cards = [self.token("A"), self.token("A")]
        self.limited()
        for card, seat in zip(cards, "BC"):
            fixed = AttackingEntryRecipient(seat, None)
            effect = existing_attacker_choice(card, None, fixed)
            self.assertEqual(effect, existing_attacker_choice(card, fixed, None))
            move, = self.prepare(effect, "A").auto_continue.prepend_effects
            self.engine.apply_effect(move, actor="A")
        self.assertEqual("B", cards[0].attacking)
        self.assertIsNone(cards[1].attacking)
        self.assertIsNone(self.combat.declared_player_attacks)

    def test_repair290_attack_CombatReach_redirect(self):
        card = self.token("A")
        commit_attack_declaration(self.combat, self.state.cards, controller="A",
            assignments=(AttackDeclarationAssignment(card.object_id, "B", "player", "B"),),
            capture_declared_players=True)
        effect = reselect_attacker_choice(card, effect_controller="D")
        illegal, = self.prepare(effect, "D")["then_by_choice"]["C"]
        self.limited()
        options = self.prepare(effect, "D")["then_by_choice"]
        self.assertNotIn("C", options)
        self.assertIn("D", options)
        before = self.combat.to_dict()
        with self.assertRaises(GameRuleError):
            self.engine.apply_effect(illegal, actor="D")
        self.assertEqual(before, self.combat.to_dict())
        self.engine.apply_effect(options["D"][0], actor="D")
        self.assertEqual("D", self.engine._defending_player_for_attacker(card.object_id, "D"))
        self.assertEqual(("B",), self.combat.declared_player_attacks.players)
