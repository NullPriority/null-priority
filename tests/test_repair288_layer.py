from unittest import TestCase

import test_absorb_limits as prevention
from quorune.characteristic_evaluation import evaluate_card_characteristics
from quorune.continuous_effect_model import ContinuousEffect, ContinuousOperation, Layer
from quorune.model import CardInstance


class LayerTests(TestCase):
    def setUp(self):
        self.card = CardInstance("obj", "ref", "oracle", "Body", "B", "B", "battlefield")
        self.base = dict(type_line="Creature", keywords=["Absorb"],
                         oracle_text="Absorb 1 (Prevent damage.)")
        self.grant = ContinuousEffect("grant", "obj", Layer.ABILITY, "6", 2,
                                      (ContinuousOperation("add_ability", "Absorb 1"),))

    def test_print_and_grant(self):
        fixture = prevention.AbsorbTests()
        fixture.setUp()
        for combat in (True, False):
            packet = fixture.packet("damage", combat=combat)
            fixture.data = evaluate_card_characteristics(self.card, self.base)
            self.assertEqual([2], fixture.amounts(packet))
            fixture.data = evaluate_card_characteristics(self.card, self.base, runtime_effects=(self.grant,))
            self.assertEqual([1, 1], fixture.data["absorb_instances"])
            options = fixture.resolve(packet).pending.choice.options
            self.assertEqual(2, len(set(options)))
            self.assertEqual(options, fixture.resolve(packet, restore=True).pending.choice.options)
            for choice in options:
                self.assertEqual([1], fixture.amounts(packet, choices=(choice,)))
            self.assertEqual([3], fixture.amounts(fixture.packet("locked", combat=combat, locked=True)))

    def test_copy_loss_and_nonexecutable(self):
        loss = ContinuousEffect("loss", "obj", Layer.ABILITY, "6", 1,
                                (ContinuousOperation("remove_ability", "Absorb"),))
        for fields, effects, expected in (
            ({}, (self.grant,), [1, 1]),
            ({}, (self.grant, loss), [1]),
            ({"executable_oracle_text": ""}, (self.grant,), [1]),
            ({"absorb_instances": []}, (self.grant,), [1]),
            ({"oracle_text": "Other creatures gain absorb 2."}, (self.grant,), [1]),
            ({"oracle_text": "Absorb 2\nAbsorb 2"}, (self.grant,), [2, 2, 1]),
        ):
            self.card.annotations["copy_overrides"] = dict(self.base, **fields)
            view = evaluate_card_characteristics(self.card, {"type_line": "Creature"},
                                                  runtime_effects=effects)
            self.assertEqual(expected, view["absorb_instances"])
