from types import SimpleNamespace
import unittest
from quorune.life_state import LifeStateError
from quorune.model import PlayerState


class LifeStateTests(unittest.TestCase):

    @staticmethod
    def host():
        state = SimpleNamespace(
            players={
                "A": PlayerState("A", "A", life=20),
                "B": PlayerState("B", "B", life=40),
            },
            active_seats=lambda: ["A", "B"],
        )
        return SimpleNamespace(state=state)

    def test_cr118_life_quote_and_announced_x_agree_with_payment_at_negative_life(self):
        from quorune.life_state import available_life_for_payment, prepare_life_payment
        from quorune.rules.casting.nonmoving_additional_costs import select_fixed_nonmoving_cost
        from quorune.rules.casting_additional_cost_groups import AnnouncedXLifeAdditionalCost

        mandatory = [AnnouncedXLifeAdditionalCost().to_descriptor()]
        for total, expected in ((-8, 0), (0, 0), (1, 1), (20, 20)):
            with self.subTest(total=total):
                host = self.host()
                host.state.players["A"].life = total
                self.assertEqual(expected, available_life_for_payment(host, "A"))
                self.assertEqual(40, available_life_for_payment(host, "B"))
                for hint in (True, False):
                    for amount in (0, expected, expected + 1):
                        option, schema = {}, {}
                        accepted, selection = select_fixed_nonmoving_cost(
                            host, "A", None, option, mandatory, {"x": amount},
                            hint=hint, choice_schema=schema, position=0,
                        )
                        self.assertIsNone(selection)
                        self.assertEqual(amount <= expected, accepted)
                        if accepted:
                            self.assertEqual(expected, schema["x"]["maximum"])
                            self.assertEqual(amount, option["announced_additional_x"])
                            self.assertEqual(amount, prepare_life_payment(host, "A", amount).amount)
                        else:
                            self.assertEqual(({}, {}), (option, schema))
                            with self.assertRaises(LifeStateError):
                                prepare_life_payment(host, "A", amount)
                self.assertEqual(total, host.state.players["A"].life)
                host.state.active_seats = lambda: ["B"]
                with self.assertRaises(LifeStateError):
                    available_life_for_payment(host, "A")
