from types import SimpleNamespace
import unittest
from unittest.mock import patch
from quorune.power_up_model import PowerUpSpec, power_up_reduction_options, reduce_power_up_requirements


class PowerUpCompilerTests(unittest.TestCase):

    def test_cr118_offering_native_reduction_matches_exact_vectors(self):
        from quorune import power_up_model
        from quorune.offering_model import offering_reduction_vectors, reduce_offering_total

        native = power_up_model._NATIVE_REDUCTION
        self.assertIsNotNone(native, "Build the native pricing binding before recording parity")
        required = dict(GENERIC=3, W=1, U=0, B=0, R=0, G=0, C=1)
        for cost, expected in (("{S}{C}{C}", dict(required, GENERIC=1, C=0)),
                               ("{W/P}{W/P}", dict(required, GENERIC=2, W=0)),
                               ("{3}{R}", dict(required, GENERIC=0))):
            with self.subTest(cost=cost):
                credit, = offering_reduction_vectors(cost)
                with patch.object(power_up_model, "_NATIVE_REDUCTION", wraps=native) as probe:
                    with patch.object(power_up_model, "apply_ordinary_mana_reduction",
                                      side_effect=AssertionError("unexpected mapping fallback")):
                        self.assertEqual(expected, reduce_offering_total(required, credit))
                        probe.assert_called_once()
                with patch.object(power_up_model, "_NATIVE_REDUCTION", None):
                    self.assertEqual(expected, reduce_offering_total(required, credit))

    def test_cr118_snow_discount_preserves_activation_life_and_snow_obligations(self):
        from quorune.activation_mana_cost import ActivationManaCostOption
        from quorune.power_up import current_power_up_mana_options
        from quorune.replacement.immutable import FrozenMap

        source = SimpleNamespace(zone="battlefield", entered_battlefield_turn_sequence=4)
        cost = {"mana_cost": "{S}{W/P}{2/U}"}
        host = SimpleNamespace(state=SimpleNamespace(turn_sequence=4), _effective_card_data=lambda _: cost)
        ability = SimpleNamespace(power_up=PowerUpSpec())
        original = ActivationManaCostOption("base", FrozenMap({"GENERIC": 3, "U": 1, "W": 1}),
                                            life_payment=2, snow_payment=1)
        base = (original,)
        def prices():
            return current_power_up_mana_options(host, source, ability, base)

        first = prices()
        self.assertEqual(2, len(first))
        self.assertEqual({(0, 1, 0, 2, 1), (2, 0, 0, 2, 1)},
                         {(row.requirements["GENERIC"], row.requirements["U"], row.requirements["W"],
                           row.life_payment, row.snow_payment) for row in first})
        cost["mana_cost"] = "{2/U}{W/P}{S}"
        self.assertEqual(first, prices())
        source.entered_battlefield_turn_sequence = 3
        self.assertEqual(base, prices())
        self.assertEqual(3, original.requirements["GENERIC"])
        source.zone = "graveyard"
        with self.assertRaises(ValueError):
            prices()

    def test_cr118_reduction_identity_and_expansion_bound(self):
        from quorune.offering_model import offering_reduction_vectors

        symbols = "{W/U/P}{W/U/P}{S}"
        vectors = power_up_reduction_options(symbols)
        self.assertEqual([(0, 2, 1), (1, 1, 1), (2, 0, 1)],
                         [(v["W"], v["U"], v["GENERIC"]) for v in vectors])
        self.assertEqual(vectors, offering_reduction_vectors(symbols))
        self.assertEqual(vectors, power_up_reduction_options("{S}{U/W/P}{W/U/P}"))
        self.assertEqual(128, len(power_up_reduction_options("{W/U}" * 127)))
        with self.assertRaisesRegex(ValueError, "closed bound"):
            power_up_reduction_options("{W/U}" * 128)

    def test_cr118_reduction_vectors_and_mapping_parity(self):
        from quorune.offering_model import offering_reduction_vectors, reduce_offering_total

        required = dict(GENERIC=3, W=1, U=0, B=0, R=0, G=0, C=1)
        for symbols, expected in (
            ("{5}", [(0, 1, 1)]),
            ("{U}{R}", [(1, 1, 1)]),
            ("{W}{W}", [(2, 0, 1)]),
            ("{C}{C}", [(2, 1, 0)]),
            ("{2/W}", [(3, 0, 1), (1, 1, 1)]),
            ("{C/W}", [(3, 1, 0), (3, 0, 1)]),
            ("{W/P}", [(3, 0, 1)]),
            ("{S}{S}", [(1, 1, 1)]),
            ("{S}{S}{S}{W}{C}", [(0, 0, 0)]),
        ):
            with self.subTest(symbols=symbols):
                credits = power_up_reduction_options(symbols)
                self.assertEqual(credits, offering_reduction_vectors(symbols))
                before = required.copy()
                actual = [reduce_offering_total(required, credit) for credit in credits]
                self.assertEqual(expected, [(v["GENERIC"], v["W"], v["C"]) for v in actual])
                with patch("quorune.power_up_model._NATIVE_REDUCTION", None):
                    self.assertEqual(actual, [dict(reduce_power_up_requirements(required, credit))
                                              for credit in credits])
                self.assertEqual(before, required)
        for malformed in ("{W/W/P}", "{S/P}", "{Q}", "{2/C}", "{C/2}", "{C/P}", "{W/W}"):
            for parse in (power_up_reduction_options, offering_reduction_vectors):
                with self.assertRaises(ValueError):
                    parse(malformed)
        with self.assertRaises(ValueError):
            reduce_offering_total(required, {"GENERIC": 1})
