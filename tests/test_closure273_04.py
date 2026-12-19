import unittest
from dataclasses import replace

from quorune.abilities import ActivatedAbility, CostChoice
from quorune.rules.forage import validate_forage_activation


class ForageValidationTests(unittest.TestCase):
    def setUp(self):
        self.ability = ActivatedAbility(
            ability_id="forage", line_index=0, oracle_line="{2}, Forage: Draw a card.",
            cost_text="{2}, Forage", effect_text="Draw a card.", zones=("battlefield",),
            mana={"GENERIC": 2}, choices=(CostChoice(kind="forage"),),
        )

    def test_fixed_price_matches_catalog(self):
        validate_forage_activation(self.ability)
        validate_forage_activation(replace(self.ability, cost_text="{1}{G}, Forage",
                                           mana={"GENERIC": 1, "G": 1}))
        for change in (dict(mana={}), dict(mana={"C": 2}), dict(cost_text="{2}, Forage twice"),
                       dict(cost_text="{2}, {T}, Forage")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_forage_activation(replace(self.ability, **change))

    def test_isolated_payment_rejects_extra_costs(self):
        for change in (dict(random_discard_payment=1), dict(discard_hand=True),
                       dict(mill_library_cost=1), dict(source_hand_return=True),
                       dict(exile_library_top=True), dict(exert_source=True)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_forage_activation(replace(self.ability, **change))
