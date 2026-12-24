"""CR 118.7. Printed credits are distinct from mana payment choices."""

import unittest
from unittest.mock import patch
from types import SimpleNamespace

from quorune import power_up_model as pricing
from quorune.activation_mana_cost import (
    ActivationManaCostOption, reduced_activation_mana_options, select_activation_mana_option,
)
from quorune.activation_usage import ActivationLimit
from quorune.offering_model import offering_reduction_vectors, reduce_offering_total
from quorune.power_up import current_power_up_mana_options
from quorune.replacement.immutable import FrozenMap


def price(**amounts):
    return {**dict.fromkeys(("GENERIC", "W", "U", "B", "R", "G", "C"), 0), **amounts}


class ReductionChoices(unittest.TestCase):
    def check_prices(self, cost, printed, expected):
        credits = pricing.power_up_reduction_options(printed)
        self.assertEqual(offering_reduction_vectors(printed), credits)
        self.assertEqual(len(expected), len(credits))
        original = cost.copy()
        for credit, residue in zip(credits, expected, strict=True):
            with self.subTest(printed=printed, credit=credit):
                self.assertEqual(residue, reduce_offering_total(cost, credit))
                self.assertIsNotNone(pricing._NATIVE_REDUCTION)
                self.assertEqual(residue, pricing._NATIVE_REDUCTION(cost, dict(credit)))
                with patch.object(pricing, "_NATIVE_REDUCTION", None):
                    self.assertEqual(residue, dict(pricing.reduce_power_up_requirements(cost, credit)))
                self.assertEqual(original, cost)

    def test_generic_shortfall_preserves_color_and_colorless(self):
        self.check_prices(price(GENERIC=2, R=1, C=1), "{3}", [price(R=1, C=1)])
        self.check_prices(price(GENERIC=2), "{3}", [price()])
        base = ActivationManaCostOption("fixed", FrozenMap(price(GENERIC=2, C=1)), 2, 1)
        reduced, = reduced_activation_mana_options([base], generic_reduction=3)
        self.assertEqual(ActivationManaCostOption("fixed", FrozenMap(price(C=1)), 2, 1), reduced)
        self.assertEqual(2, base.requirements["GENERIC"])

    def test_missing_type_and_only_excess_credit_generic(self):
        for symbol in ("R", "C"):
            single = "{" + symbol + "}"
            self.check_prices(price(GENERIC=2, U=1), single, [price(GENERIC=1, U=1)])
            total = price(GENERIC=3, U=1, **{symbol: 1})
            self.check_prices(total, single, [price(GENERIC=3, U=1)])
            self.check_prices(total, single * 2, [price(GENERIC=2, U=1)])

    def test_hybrid_is_one_half_per_symbol(self):
        self.check_prices(price(GENERIC=3, R=1), "{2/R}", [
            price(GENERIC=3), price(GENERIC=1, R=1),
        ])
        self.check_prices(price(GENERIC=4, R=2), "{2/R}{2/R}", [
            price(GENERIC=4), price(GENERIC=2, R=1), price(R=2),
        ])

    def test_compound_credits_match_before_spill_and_never_cross_types(self):
        # C/C overflow and snow consume two generic. The hybrid may then
        # cancel R or spend both remaining generic, never both.
        self.check_prices(price(GENERIC=4, C=1, R=1, U=1), "{C}{2/R}{C}{S}", [
            price(GENERIC=2, U=1), price(R=1, U=1),
        ])
        self.assertEqual(offering_reduction_vectors("{C}{2/R}{C}{S}"),
                         pricing.power_up_reduction_options("{S}{C}{C}{2/R}"))
        self.check_prices(price(GENERIC=1, U=1), "{R}{C}{S}", [price(U=1)])

    def test_phyrexian_has_no_life_branch_and_snow_only_credits_generic(self):
        self.check_prices(price(GENERIC=1, B=1), "{B/P}", [price(GENERIC=1)])
        self.check_prices(price(B=1, R=1), "{B/R/P}", [price(B=1), price(R=1)])
        self.check_prices(price(GENERIC=3, R=1), "{S}{S}", [price(GENERIC=1, R=1)])
        self.check_prices(price(C=1), "{S}", [price(C=1)])
        self.check_prices(price(R=1), "{S}{S}", [price(R=1)])

    def test_phyrexian_credit_removes_black_without_offering_life(self):
        source = SimpleNamespace(zone="battlefield", entered_battlefield_turn_sequence=5)
        host = SimpleNamespace(
            state=SimpleNamespace(turn_sequence=5),
            _effective_card_data=lambda _: {"mana_cost": "{B/P}"},
        )
        base = ActivationManaCostOption("black", FrozenMap(price(GENERIC=1, B=1)))
        ability = SimpleNamespace(power_up=pricing.PowerUpSpec())
        only, = current_power_up_mana_options(host, source, ability, [base])
        self.assertEqual(price(GENERIC=1), dict(only.requirements))
        self.assertEqual(0, only.life_payment)
        host.state.turn_sequence += 1
        self.assertEqual((base,), current_power_up_mana_options(host, source, ability, [base]))

    def test_shared_expansion_keeps_each_callers_input_contract(self):
        self.assertEqual((FrozenMap(price()),), offering_reduction_vectors(None))
        self.assertEqual((FrozenMap(price(R=1)),), offering_reduction_vectors(" {r} "))
        self.assertEqual((FrozenMap(price()),), pricing.power_up_reduction_options("{X}{Y}{Z}"))
        with self.assertRaises(ValueError):
            offering_reduction_vectors("{Y}")
        for cost in (None, "{r}", " {R} "):
            with self.assertRaises(ValueError):
                pricing.power_up_reduction_options(cost)

    def test_malformed_credit_does_not_get_a_free_branch(self):
        for parse in (pricing.power_up_reduction_options, offering_reduction_vectors):
            for invalid in ("{R/R/P}", "{2/P}", "{P}", "{C/P}", "{S/P}", "{2/2}", "{S}junk"):
                with self.subTest(parse=parse.__name__, invalid=invalid), self.assertRaises(ValueError):
                    parse(invalid)
        with self.assertRaises(ValueError):
            pricing.power_up_reduction_options("{2/R}" * 128)
        with self.assertRaises(ValueError):
            reduce_offering_total(price(R=1), {"R": 1})

    def test_payer_must_select_one_live_price_and_can_replay_it(self):
        card = {"mana_cost": "{2/R}", "type_line": "Creature"}
        host = SimpleNamespace(
            state=SimpleNamespace(turn_sequence=3, players={}), _effective_card_data=lambda _: card,
            _cost_is_affordable=lambda seat, requirements, **kwargs: seat == "A",
        )
        source = SimpleNamespace(zone="battlefield", entered_battlefield_turn_sequence=3)
        base = (ActivationManaCostOption("base", FrozenMap(price(GENERIC=3, R=1)), 2, 1),)
        ability = SimpleNamespace(
            power_up=pricing.PowerUpSpec(), ability_id="test-power-up",
            mana_cost_options=base, activation_limit=ActivationLimit.POWER_UP_ONCE,
        )

        def choices():
            return current_power_up_mana_options(host, source, ability, base)

        first = choices()
        self.assertCountEqual([price(GENERIC=3), price(GENERIC=1, R=1)],
                              [dict(option.requirements) for option in first])
        self.assertEqual(2, len({option.option_id for option in first}))
        self.assertEqual(first, choices())
        with patch("quorune.life_state.available_life_for_payment", return_value=2):
            def select(key):
                return select_activation_mana_option(host, "A", source, ability, key)

            with self.assertRaises(ValueError):
                select(None)
            with self.assertRaises(ValueError):
                select_activation_mana_option(host, "B", source, ability, first[0].option_id)
            for option in first:
                self.assertEqual(option, select(option.option_id))
                self.assertEqual((2, 1), (option.life_payment, option.snow_payment))
            card["mana_cost"] = "{B/P}"
            with self.assertRaises(ValueError):
                select(first[0].option_id)
            only = select(None)
            self.assertEqual(price(GENERIC=2, R=1), dict(only.requirements))
            self.assertEqual((2, 1), (only.life_payment, only.snow_payment))

    def test_zero_price_only_defaults_on_omission_and_preserves_other_costs(self):
        card = {"mana_cost": "{2/R}", "type_line": "Creature"}
        source = SimpleNamespace(zone="battlefield", entered_battlefield_turn_sequence=3)
        host = SimpleNamespace(
            state=SimpleNamespace(turn_sequence=3, players={}), _effective_card_data=lambda _: card,
            _cost_is_affordable=lambda seat, requirements, **kw: (
                seat == "A" and not any(requirements.values()) and kw["snow_required"] == 1
            ),
        )
        base = ActivationManaCostOption("base", FrozenMap(price(GENERIC=2)), 2, 1)
        ability = SimpleNamespace(
            power_up=pricing.PowerUpSpec(), ability_id="test-power-up",
            mana_cost_options=(base,), activation_limit=ActivationLimit.POWER_UP_ONCE,
        )

        def select(key):
            return select_activation_mana_option(host, "A", source, ability, key)

        with patch("quorune.life_state.available_life_for_payment", return_value=2) as life:
            free = select(None)
            self.assertEqual(price(), dict(free.requirements))
            self.assertEqual((2, 1), (free.life_payment, free.snow_payment))
            self.assertEqual(free, select(free.option_id))
            for invalid in (False, 0, "", [], {}, "base"):
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    select(invalid)
            life.return_value = 1
            with self.assertRaises(ValueError):
                select(free.option_id)
            life.return_value = 2
            host.state.turn_sequence += 1
            with self.assertRaises(ValueError):
                select(free.option_id)

    def test_modified_hybrid_rechecks_payer_discount_before_zero_payment(self):
        from quorune.activation_cost_modifiers import FixedActivationCostModifierSpec
        from quorune.activation_mana_cost import current_activation_mana_options

        counts = {"A": 1, "B": 0}
        host = SimpleNamespace(
            state=SimpleNamespace(turn_sequence=3, players={}),
            _effective_card_data=lambda _: {"mana_cost": "{2/R}", "type_line": "Creature"},
            _legendary_creatures_controlled=counts.__getitem__,
            _cost_is_affordable=lambda seat, requirements, **kw: not any(requirements.values()),
        )
        source = SimpleNamespace(zone="battlefield", entered_battlefield_turn_sequence=3)
        base = ActivationManaCostOption("base", FrozenMap(price(GENERIC=2, R=1)))
        ability = SimpleNamespace(
            power_up=pricing.PowerUpSpec(), ability_id="test-power-up",
            mana_cost_options=(base,), activation_limit=ActivationLimit.POWER_UP_ONCE,
            generic_reduction_per_legendary_creature=1,
        )
        modifiers = (FixedActivationCostModifierSpec(-1, subject_relation="any"),)

        def options(seat, adjustments):
            return current_activation_mana_options(host, seat, ability, source, modifiers=adjustments)

        # The red arm cancels R. The numeric arm can only consume generic.
        for seat, adjustments, residual in (
            ("A", modifiers, 0), ("B", modifiers, 1), ("A", (), 1), ("B", (), 2),
        ):
            with self.subTest(seat=seat, modifiers=adjustments):
                self.assertCountEqual(
                    [price(GENERIC=residual), price(R=1)],
                    [dict(option.requirements) for option in options(seat, adjustments)],
                )
        with patch("quorune.life_state.available_life_for_payment", return_value=0):
            def select(key):
                return select_activation_mana_option(host, "A", source, ability, key, modifiers=modifiers)

            free = select(None)
            self.assertEqual(price(), dict(free.requirements))
            self.assertEqual(free, select(free.option_id))
            counts["A"] = 0
            with self.assertRaises(ValueError):
                select(free.option_id)
            self.assertEqual(price(GENERIC=2, R=1), dict(base.requirements))
