import unittest
from types import SimpleNamespace
from unittest.mock import patch

from quorune.activation_mana_cost import (
    fixed_complex_activation_mana_options as options,
    reduced_activation_mana_options,
)
from quorune.engine import CommanderEngine
from quorune.mana import ManaPlanError, ProductionChoice, auto_plan_payment
from quorune.printed_mana_cost_model import CURRENT_PRINTED_MANA_COST_VERSION
from quorune.rules.casting.costs import _printed_or_fixed_cast_base
from quorune.rules.casting.face_queries import printed_phyrexian_cast_options
from quorune.rules.face_characteristic_values import printed_face_colors
from quorune.util import pay_mana_from_pool


class SymbolTests(unittest.TestCase):
    def quote(self, cost, waived=False):
        host = SimpleNamespace(
            state=SimpleNamespace(printed_mana_cost_version=CURRENT_PRINTED_MANA_COST_VERSION),
            card_record=lambda card: SimpleNamespace(mana_cost=cost),
            _mana_vector=CommanderEngine._mana_vector,
        )
        host._compiled_printed_cost_options = CommanderEngine._compiled_printed_cost_options.__get__(host)
        with patch("quorune.rules.casting.face_queries.current_printed_cast_mana_cost", return_value=cost):
            return _printed_or_fixed_cast_base(
                host, "A", SimpleNamespace(zone="hand"), None, x_value=None, hint=False,
                cast_without_mana=waived, alternative_base=None, suppress_source_costs=False,
                resolving_paid_zone=None,
            )[0]

    def test_absence(self):
        self.assertEqual([], self.quote(""))
        self.assertEqual("normal", self.quote("{0}")[0]["id"])
        self.assertEqual("without_mana_cost", self.quote("", True)[0]["id"])

    def test_hybrids(self):
        for token, colors, arms in (
            ("C/R", "R", ({"C": 1}, {"R": 1})),
            ("W/U", "WU", ({"W": 1}, {"U": 1})),
            ("2/B", "B", ({"GENERIC": 2}, {"B": 1})),
        ):
            cost = "{" + token + "}"
            self.assertEqual(set(colors), set(printed_face_colors({"mana_cost": cost})))
            vectors = [dict(option.requirements) for option in options({}, (token,))]
            self.assertCountEqual(vectors, [row["requirements"] for row in self.quote(cost)])
            self.assertCountEqual(vectors, [CommanderEngine._mana_vector(arm) for arm in arms])
            for vector in vectors:
                if token == "C/R":
                    with self.assertRaises(ValueError):
                        pay_mana_from_pool({"G": 1}, vector)
                    pool = {"R": 1, "C": 1}
                    self.assertEqual(pay_mana_from_pool(pool, vector),
                                     pay_mana_from_pool(pool, vector, payment={k: v for k, v in vector.items() if v}))

    def test_invalid(self):
        for symbol in ("W/W", "U/W", "Z", "R/C", "2/C", "B/2", "C/P"):
            self.assertEqual((), options({}, (symbol,)))
            self.assertEqual([], self.quote("{" + symbol + "}"))
        self.assertEqual([], self.quote("{W}junk"))
        with self.assertRaises(ValueError):
            printed_phyrexian_cast_options("{R/P}junk", x_value=0, commander_tax=0)

    def test_snow(self):
        prices = options({"GENERIC": 1}, ("C/R", "S", "R/P"))
        mixed = printed_phyrexian_cast_options("{1}{C/R}{S}{R/P}", x_value=0, commander_tax=0)
        self.assertEqual(4, len(mixed))
        self.assertTrue(all(row["snow"] == 1 for row in mixed))
        price = next(p for p in reduced_activation_mana_options(prices, generic_reduction=4)
                     if p.life_payment and p.requirements["C"])
        self.assertEqual(1, price.snow_payment)
        pool = ProductionChoice.parse("{S}{S}").select({"C": 2})
        kwargs = dict(starting_pool=pool, snow_required=price.snow_payment)
        with self.assertRaises(ManaPlanError):
            auto_plan_payment(dict(price.requirements), (), **kwargs)
        plan = auto_plan_payment(dict(price.requirements), (), starting_snow_pool={"C": 1}, **kwargs)
        self.assertEqual((1, 1), (plan.snow_payment["C"], plan.payment["C"]))

    def test_outputs(self):
        for symbol, arms, invalid in (
            ("{3}", ({"C": 3},), {"C": 2, "c": 1}),
            ("{0}", ({},), None),
            ("{2/W}", ({"C": 2}, {"W": 1}), {"C": 2, "W": 1}),
            ("{R/P}", ({"R": 1},), {"R": True}),
            ("{S}{S}", ({"C": 2},), {"S": 2}),
        ):
            choice = ProductionChoice.parse(symbol)
            self.assertEqual([choice.select(arm) for arm in arms], list(choice.bundles()))
            for arm in arms:
                plan = auto_plan_payment(arm, (), starting_pool=choice.select(arm))
                self.assertEqual(choice.select(arm), plan.payment)
            with self.assertRaises(ValueError):
                choice.select(invalid)
