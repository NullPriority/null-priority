"""CR 202.3, 202.3e-g. Exercise production consumers, not a parallel calculator."""

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from quorune.errors import GameRuleError
from quorune.selection.exile_cast import (
    OneShotExileCastChoiceOwnerMixin,
    mana_value_of_cost,
)


class SymbolManaValueTests(TestCase):
    def test_repeated_variable_is_local_to_each_announcement(self):
        cost = "{X}{X}{2}{U}{R}"
        self.assertEqual(mana_value_of_cost(cost, x_value=4), 12)
        self.assertEqual(mana_value_of_cost(cost, x_value=1), 6)
        self.assertEqual(mana_value_of_cost(cost), 4)
        self.assertEqual(mana_value_of_cost(cost, x_value=4), 12)

    def test_component_maxima_and_life_alternatives(self):
        for cost, expected in (
            ("{2/W}", 2), ("{W/U}", 1), ("{C/R}", 1),
            ("{B/P}", 1), ("{U/R/P}", 1), ("{2/W}{W/U}{B/P}", 4),
            ("{X}{X}{2/W}{U/R/P}{HW}", 11.5),
        ):
            with self.subTest(cost=cost):
                self.assertEqual(mana_value_of_cost(cost, x_value=4), expected)

    def test_noncanonical_symbols_and_announcements_fail_closed(self):
        for cost in ("{P/W}", "{P/P}", "{W/U/R}", "{2/2}", "{2/W/P}",
                     "{W//U}", "{H}", "{HH}", "{²}", "junk{W}", "{X}{}", None):
            with self.subTest(cost=cost), self.assertRaises(GameRuleError):
                mana_value_of_cost(cost)
        for value in (-1, 1.5, False, "4", None):
            with self.subTest(value=value), self.assertRaises(GameRuleError):
                mana_value_of_cost("{X}", x_value=value)

    def test_exile_options_compare_free_spell_by_cost_before_payment(self):
        class Offers(OneShotExileCastChoiceOwnerMixin):
            semantics = {}

            def card_record(self, card):
                return record

            def _trusted_generic_spell(self, record):
                return True

            def _cast_cost_options(self, actor, card, program, **kwargs):
                offered.append((actor, kwargs["force_without_mana_cost"]))
                return [{"id": "free", "private": "secret"}]

        card = SimpleNamespace(zone="exile", annotations={})
        record = SimpleNamespace(oracle_id="unit", layout="normal", faces=(), type_line="Creature",
                                 mana_cost="{X}{X}{2/W}{U/R/P}{HW}")
        offered = []
        options = Offers()._one_shot_exile_cast_options
        with patch("quorune.rules.casting.proposal._static_cast_rule_state",
                   return_value=(None, ())):
            self.assertEqual(options(actor="A", card=card, maximum_mana_value=3.5), ())
            for actor in ("A", "B", "A"):
                result = options(actor=actor, card=card, maximum_mana_value=4)
                self.assertEqual(result, ({"id": "free", "mana_value": 3.5},))
            record.mana_cost = "{P/P}"
            self.assertEqual(options(actor="B", card=card, maximum_mana_value=4), ())
        self.assertEqual(offered, [("A", True), ("B", True), ("A", True)])
        self.assertEqual(vars(card), {"zone": "exile", "annotations": {}})

    def test_actual_payment_variants_do_not_change_the_stack_total(self):
        from quorune.rules.casting.face_queries import printed_phyrexian_cast_options
        from quorune.rules.face_characteristic_values import printed_face_mana_value

        cost = "{X}{X}{2/W}{B/P}"
        face = {"mana_cost": cost}
        self.assertEqual(printed_face_mana_value(face), 3)
        prices = printed_phyrexian_cast_options(cost, x_value=4, commander_tax=2)
        arms = set()
        for price in prices:
            req = price["requirements"]
            arms.add((req["GENERIC"], req.get("W", 0), req.get("B", 0),
                      price.get("printed_phyrexian_life", 0)))
            self.assertEqual(mana_value_of_cost(cost, x_value=4), 11)
        self.assertEqual(arms, {(10, 1, 1, 0), (10, 1, 0, 2),
                                (12, 0, 1, 0), (12, 0, 0, 2)})
        self.assertEqual(printed_face_mana_value(face), 3)

    def test_exact_half_units_and_overflow(self):
        self.assertEqual(mana_value_of_cost(""), 0)
        self.assertEqual(mana_value_of_cost("{HW}"), 0.5)
        self.assertEqual(mana_value_of_cost("{HW}{HR}{0}{C}{S}"), 3)
        for value in (2**53, 10**400):
            with self.assertRaises(GameRuleError):
                mana_value_of_cost("{X}{HW}", x_value=value)
