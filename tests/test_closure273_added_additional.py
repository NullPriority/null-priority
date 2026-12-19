"""Additional cost boundaries, including post-move state and effective values."""

import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules.casting_additional_costs import AdditionalCostError, CostXBinding, valid_announced_x
from quorune.rules.collect_evidence import EvidenceCost, offer_evidence
from quorune.zone_transitions import ZoneTransitionOwner


class AdditionalTests(InheritedNativeFixture, unittest.TestCase):
    def test_unbounded_scalar_and_declared_identity(self):
        for value in (0, 3, 10**100):
            self.assertTrue(valid_announced_x(value))
            binding = CostXBinding(value)
            self.assertTrue(binding.matches(value))
            self.assertFalse(binding.matches(value + 1))
            self.assertFalse(binding.matches(float(value)))
        for bad in (-1, False, 3.0):
            self.assertFalse(valid_announced_x(bad))
            self.assertFalse(valid_announced_x(3, bad))
            with self.assertRaises(AdditionalCostError):
                CostXBinding(bad)
        self.assertFalse(CostXBinding(None).matches(0))

    def setUp(self):
        self.engine = self.session(7015927).engine
        self.card = self.add(self.engine, "Control Magic", zone="graveyard")
        self.cost = EvidenceCost(4, "linked")

    def offer(self, spell=None):
        return offer_evidence(self.engine, "A", self.cost, can_exile=lambda _: True, spell=spell)

    def test_effective_value_controls_offer_and_payment(self):
        offer = self.offer()
        refs = offer.choice_schema("A")["legal_refs"]
        before = authoritative_state_hash(self.engine.state)
        with patch.object(type(self.engine), "_effective_card_data", return_value={"mana_value": 3}):
            self.assertIsNone(self.offer())
            with self.assertRaises(GameRuleError):
                offer.submit(self.engine, "A", refs, can_exile=lambda _: True)
        self.assertEqual(before, authoritative_state_hash(self.engine.state))
        offer.submit(self.engine, "A", refs, can_exile=lambda _: True)
        self.assertEqual("exile", self.card.zone)

    def test_missing_exile_membership_rolls_back(self):
        offer = self.offer()
        before = authoritative_state_hash(self.engine.state)
        move = ZoneTransitionOwner.move_cards_simultaneously

        def corrupt(owner, changes, **options):
            moved = move(owner, changes, **options)
            self.engine.state.players["A"].zones["exile"].remove(self.card.object_id)
            return moved

        with patch.object(ZoneTransitionOwner, "move_cards_simultaneously", corrupt):
            with self.assertRaisesRegex(GameRuleError, "did not reach exile"):
                offer.submit(self.engine, "A", [self.card.ref], can_exile=lambda _: True)
        self.assertEqual(before, authoritative_state_hash(self.engine.state))

    def test_duplicate_spell_source_is_ambiguous(self):
        from dataclasses import replace
        from quorune.model import StackItem

        source = self.add(self.engine, "Generic Bound Body", zone="hand")
        self.engine.state.players["A"].zones["hand"].remove(source.object_id)
        source.zone = "stack"
        item = StackItem("s1", "S1", "spell", "A", "Paid", card_object_id=source.object_id)
        self.engine.state.stack.append(item)
        self.assertIsNotNone(self.offer(item))
        self.engine.state.stack.append(replace(item, stack_id="s2", ref="S2"))
        self.assertIsNone(self.offer(item))

    def test_activation_uses_only_controller_declarations(self):
        from types import SimpleNamespace
        from quorune.activation_x import activation_x_binding

        ability = SimpleNamespace(chooses_activation_x=False)
        self.assertIsNone(activation_x_binding(ability, {"x": 8}))
        ability.chooses_activation_x = True
        ability.announced_x_minimum = 0
        response = {"x": 3}
        binding = activation_x_binding(ability, response)
        response["x"] = 2
        self.assertEqual(3, binding.declared)
        self.assertFalse(binding.matches(response["x"]))
        self.assertEqual(0, activation_x_binding(ability, {"x": 0}).declared)
        ability.announced_x_minimum = 1
        for bad in ({}, {"x": 0}, {"x": True}, {"x": 1.0}):
            with self.assertRaises(ValueError):
                activation_x_binding(ability, bad)
