"""CR 107 payment, declaration, and sealed entry boundaries."""

from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune import native_rules
from quorune.activation_x import bind_activation_target_cardinality
from quorune.entry_x_amount_model import EntryXAmountSpec, resolve_entry_x_for_occurrence
from quorune.mana_spending_model import ManaSpendingMode, ManaSpendingPolicy
from quorune.query_effect_amount_model import PublicQueryAmountError
from quorune.ravenous_model import ENTRY_X_FIELD, EntryXInformation
from quorune.rules.casting.face_queries import printed_phyrexian_cast_options
from quorune.rules.face_characteristic_values import printed_face_mana_value
from quorune.selection.exile_cast import mana_value_of_cost
from quorune.target_cardinality import AnnouncedTargetCardinality
from quorune.util import mana_cost_to_vector, pay_mana_from_pool, spendable_total


class NumericPaymentTests(unittest.TestCase):
    def test_exact_integer_boundary(self):
        # 107.1, 107.1a, 107.1b. Reject before truncation, including -0.5.
        policy = ManaSpendingPolicy(frozenset({ManaSpendingMode.ANY_COLOR}))
        for backend in (native_rules.native, None):
            with patch.object(native_rules, "native", backend):
                for bad in (True, False, 1.5, -0.5, -1, "1"):
                    with self.subTest(bad=bad, native=backend is not None):
                        with self.assertRaises(ValueError):
                            spendable_total({"R": bad})
                        for mode in (None, policy):
                            for pool, cost, payment in (
                                ({"R": bad}, {}, None),
                                ({"R": 2}, {"R": bad}, None),
                                ({"R": 2}, {"GENERIC": bad}, None),
                                ({"R": 2}, {"R": max(0, int(bad))}, {"R": bad}),
                            ):
                                before = pool.copy()
                                with self.assertRaises(ValueError):
                                    pay_mana_from_pool(pool, cost, payment=payment, spending_policy=mode)
                                self.assertEqual(pool, before)
                huge = 2**65
                remaining, spent = pay_mana_from_pool({"R": huge}, {"GENERIC": huge})
                self.assertEqual((remaining["R"], spent["R"]), (0, huge))

    def test_fixed_generic_and_colorless_matrix(self):
        # 107.4a-c. No spending effects. Only generic accepts every unit.
        for wanted in "WUBRGC1":
            cost, complex_symbols = mana_cost_to_vector("{" + wanted + "}")
            self.assertEqual(complex_symbols, [])
            for actual in "WUBRGC":
                pool = {actual: 1}
                for payment in (None, pool.copy()):
                    if wanted in (actual, "1"):
                        result = pay_mana_from_pool(pool, cost, payment=payment)
                        self.assertEqual(result, pay_mana_from_pool(pool, cost, payment=payment))
                        remaining, spent = result
                        self.assertEqual((sum(remaining.values()), spent[actual]), (0, 1))
                    else:
                        with self.assertRaises(ValueError):
                            pay_mana_from_pool(pool, cost, payment=payment)
                    self.assertEqual(pool, {actual: 1})

    def test_variable_symbols_share_one_price(self):
        # 107.3g, 107.3i, 107.4, 107.4b. Both Xs share the declaration.
        cost = "{X}{X}{2}{B/P}"
        self.assertEqual(printed_face_mana_value({"mana_cost": cost}), 3)
        self.assertEqual(mana_value_of_cost(cost, x_value=4), 11)
        options = printed_phyrexian_cast_options(cost, x_value=4, commander_tax=0)
        self.assertEqual(len(options), 2)
        self.assertEqual({opt["requirements"]["GENERIC"] for opt in options}, {10})
        life = next(opt for opt in options if opt.get("printed_phyrexian_life") == 2)
        for color in "WUBRGC":
            pay_mana_from_pool({color: 10}, life["requirements"])
            with self.assertRaises(ValueError):
                pay_mana_from_pool({color: 9}, life["requirements"])

    def test_activation_declarations_are_local(self):
        # 107.3, 107.3a, 107.3k. Reusing the source cannot change a prior binding.
        ability = SimpleNamespace(chooses_activation_x=True, announced_x_minimum=0)
        schema = {"count_parameter": AnnouncedTargetCardinality().to_dict()}
        first = bind_activation_target_cardinality(ability, schema, {"x": 5})
        self.assertEqual(bind_activation_target_cardinality(ability, schema, {"x": 0}), {"count": 0})
        for bad in ({}, {"x": -1}, {"x": 1.5}, {"x": True}):
            with self.assertRaises(ValueError):
                bind_activation_target_cardinality(ability, schema, bad)
        self.assertEqual(first, {"count": 5})
        self.assertEqual(schema, {"count_parameter": AnnouncedTargetCardinality().to_dict()})

    def test_any_number_includes_zero(self):
        # 107.1c. The object count limits the maximum, never the minimum.
        spec = AnnouncedTargetCardinality("up_to", "any_number", 2)
        for count in (0, 1, 23):
            self.assertEqual(spec.bounds(count), (0, count))
        for bad in (None, -1, 2.5, True):
            with self.assertRaises(ValueError):
                spec.bounds(bad)

    def test_entry_x_identity_and_both_roundings(self):
        # 107.1a, 107.3m. Reject a different incarnation even with matching physical ID.
        for amount, up, down in ((0, 0, 0), (5, 3, 2), (6, 3, 3)):
            context = {"event": "permanent.enter", "source_logical_object_id": "a@1",
                       ENTRY_X_FIELD: EntryXInformation("a", "a@1", amount).to_dict()}
            for version, expected in ((1, amount), (2, up), (3, down)):
                spec = EntryXAmountSpec(schema_version=version).to_dict()
                self.assertEqual(resolve_entry_x_for_occurrence(
                    spec, source_object_id="a", context=context), expected)
                with self.assertRaises(PublicQueryAmountError):
                    resolve_entry_x_for_occurrence(spec, source_object_id="a",
                        context={**context, "source_logical_object_id": "a@2"})
