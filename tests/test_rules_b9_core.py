"""Focused conformance tests for B9 rules (CR 111.8, 113.10-113.12, 115.1-115.5, 115.10a)."""

from types import SimpleNamespace
import unittest

from quorune.continuous_effect_model import _OPERATION_LAYERS, ContinuousOperation, Layer
from quorune.continuous_effects import CharacteristicState, _apply_ability_operation
from quorune.model import CardInstance, StackItem
from quorune.selection.targeting import TargetSelectionOwnerMixin
from quorune.targets import target_plan
from quorune.zone_transitions import ZoneTransitionOwner


class B9CoreRulesTests(unittest.TestCase):
    def test_b9_111_8_departed_token_cannot_move_to_another_zone_or_battlefield(self):
        # CR 111.8: a token that has left the battlefield can't move to another zone
        # or come back onto the battlefield; a real card object is unaffected.
        mixin = ZoneTransitionOwner.__new__(ZoneTransitionOwner)
        departed_token = CardInstance(
            "tok-1", "T1", "tok-oracle", "Soldier", "A", "A", "graveyard",
            is_token=True, has_left_battlefield=True,
        )
        bf_token = CardInstance(
            "tok-2", "T2", "tok-oracle", "Soldier", "A", "A", "battlefield", is_token=True
        )
        normal_card = CardInstance(
            "card-1", "C1", "card-oracle", "Bear", "A", "A", "graveyard", is_token=False
        )
        # Positive: departed token cannot move to exile or return to battlefield.
        self.assertTrue(mixin._departed_token_cannot_move(departed_token, "battlefield"))
        self.assertTrue(mixin._departed_token_cannot_move(departed_token, "exile"))
        self.assertTrue(mixin._departed_token_cannot_move(departed_token, "hand"))
        # Same zone is not a zone change.
        self.assertFalse(mixin._departed_token_cannot_move(departed_token, "graveyard"))
        # Contrary: token still on battlefield can leave; normal card in graveyard can return.
        self.assertFalse(mixin._departed_token_cannot_move(bf_token, "graveyard"))
        self.assertFalse(mixin._departed_token_cannot_move(normal_card, "battlefield"))

    def test_b9_113_10_add_and_remove_abilities_and_all_instances_and_timestamp(self):
        # CR 113.10: Effects can add ("gains"/"has") or remove ("loses") abilities.
        state = CharacteristicState(name="Grizzly Bears", abilities=[])
        _apply_ability_operation(state, ContinuousOperation("add_ability", "Flying"))
        self.assertIn("Flying", state.abilities)
        _apply_ability_operation(state, ContinuousOperation("remove_ability", "Flying"))
        self.assertNotIn("Flying", state.abilities)

        # CR 113.10b: Removing an ability removes ALL instances of it.
        dup_state = CharacteristicState(
            name="Multiple Instances", abilities=["Flying", "flying", "Vigilance"]
        )
        _apply_ability_operation(dup_state, ContinuousOperation("remove_ability", "Flying"))
        self.assertEqual(["Vigilance"], dup_state.abilities)

        # CR 113.10c: When add and remove apply in timestamp order, the most recent prevails.
        add_then_remove = CharacteristicState(name="Order A", abilities=[])
        _apply_ability_operation(add_then_remove, ContinuousOperation("add_ability", "Haste"))
        _apply_ability_operation(add_then_remove, ContinuousOperation("remove_ability", "Haste"))
        self.assertNotIn("Haste", add_then_remove.abilities)

        remove_then_add = CharacteristicState(name="Order B", abilities=["Haste"])
        _apply_ability_operation(remove_then_add, ContinuousOperation("remove_ability", "Haste"))
        _apply_ability_operation(remove_then_add, ContinuousOperation("add_ability", "Haste"))
        self.assertIn("Haste", remove_then_add.abilities)

    def test_b9_113_11_cant_have_removes_existing_and_blocks_subsequent_grants(self):
        # CR 113.11: "can't have" removes an existing ability and prevents effects
        # from adding it afterwards (even with a newer timestamp).
        state = CharacteristicState(name="Archetype Target", abilities=["Hexproof", "Flying"])
        _apply_ability_operation(state, ContinuousOperation("prohibit_ability", "Hexproof"))
        self.assertNotIn("Hexproof", state.abilities)
        self.assertIn("Flying", state.abilities)
        self.assertIn("hexproof", state.prohibited_keywords)

        # Subsequent grant of prohibited ability does not apply.
        _apply_ability_operation(state, ContinuousOperation("add_ability", "Hexproof"))
        self.assertNotIn("Hexproof", state.abilities)

        # Contrary: granting an unprohibited ability still succeeds.
        _apply_ability_operation(state, ContinuousOperation("add_ability", "Trample"))
        self.assertIn("Trample", state.abilities)

    def test_b9_113_12_characteristic_setting_is_distinct_from_ability_grant(self):
        # CR 113.12: Setting a color/characteristic is distinct from granting an ability.
        state = CharacteristicState(name="Runeclaw Bear", colors={"G"}, abilities=[])
        _apply_ability_operation(state, ContinuousOperation("add_ability", "Flying"))
        self.assertTrue(state.abilities)
        # Removing the ability leaves characteristics untouched.
        _apply_ability_operation(state, ContinuousOperation("remove_ability", "Flying"))
        self.assertEqual([], state.abilities)
        self.assertEqual({"G"}, state.colors)

        # Setting color operates in COLOR layer, not ABILITY layer.
        self.assertEqual(Layer.COLOR, _OPERATION_LAYERS[ContinuousOperation("add_colors", ("R",)).op])
        self.assertEqual(Layer.ABILITY, _OPERATION_LAYERS[ContinuousOperation("add_ability", "Flying").op])

    def test_b9_115_5_stack_object_cannot_target_itself(self):
        # CR 115.5: A spell or ability on the stack is an illegal target for itself.
        mixin = TargetSelectionOwnerMixin.__new__(TargetSelectionOwnerMixin)
        mixin.state = SimpleNamespace(
            players={"A": object(), "B": object()}, stack=[],
            turn_sequence=0, combat=None, turn_history=None,
        )
        mixin._relation_matches = lambda ref, controller, relation: True

        self_spell = StackItem("s1", "S1", "spell", "A", "Counterspell")
        other_spell = StackItem("s2", "S2", "spell", "B", "Giant Growth")
        group = target_plan({"zones": ["stack"], "categories": ["spell"], "count": 1}).groups[0]

        self_row = {"ref": "S1", "zone": "stack", "category": "spell", "item": self_spell}
        other_row = {"ref": "S2", "zone": "stack", "category": "spell", "item": other_spell}

        # Positive: illegal for S1 to target S1.
        self.assertFalse(
            mixin._target_row_matches("A", group, self_row, source_ref="S1", as_target=True)
        )
        # Contrary: legal for S1 to target S2, and non-target checks (as_target=False) are not blocked.
        self.assertTrue(
            mixin._target_row_matches("A", group, other_row, source_ref="S1", as_target=True)
        )
        self.assertTrue(
            mixin._target_row_matches("A", group, self_row, source_ref="S1", as_target=False)
        )

    def test_b9_115_1_and_115_2_target_plan_defaults_to_battlefield_and_requires_explicit_other_zones(self):
        # CR 115.2: Only permanents are legal targets unless the spell/ability specifies
        # another zone, a player, or a stack object.
        perm_plan = target_plan({"zones": ["battlefield"], "categories": ["permanent"], "count": 1})
        self.assertEqual(("battlefield",), perm_plan.groups[0].zones)
        self.assertEqual(("permanent",), perm_plan.groups[0].categories)
        self.assertEqual((1, 1), (perm_plan.groups[0].min_targets, perm_plan.groups[0].max_targets))

        # CR 115.2: Default zone when omitted is strictly battlefield.
        self.assertEqual(("battlefield",), target_plan({}).groups[0].zones)
        # CR 115.10a: Empty target groups produce an empty target plan (untargeted).
        untargeted = target_plan({"groups": []})
        self.assertEqual((), untargeted.groups)
        self.assertEqual(0, len(untargeted.groups))
