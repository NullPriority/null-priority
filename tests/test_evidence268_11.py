"""CR 701.10-11. Exercise version dispatch and the live layer journal."""

import unittest

import test_power_toughness_switch as switch
from quorune.effect_runtime.characteristic_version_dispatch import apply_versioned_characteristic_effect
from quorune.rules.fixed_stat_multipliers import CHARACTERISTIC_OPERATION, STAT_MULTIPLIER_VERSION


class SignedLayerTests(unittest.TestCase):
    def test_signed_axes_lock_at_resolution_and_later_counters_are_not_scaled(self):
        fixture = switch.PowerToughnessSwitchRuntimeTests
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        helper = fixture()
        for index, (factor, axis, result, later) in enumerate((
            (3, "power", (-3, 3), (-2, 4)),
            (3, "toughness", (-1, 9), (0, 10)),
            (3, "power and toughness", (-3, 9), (-2, 10)),
            (2, "power and toughness", (-2, 6), (-1, 7)),
        )):
            with self.subTest(factor=factor, axis=axis):
                session = helper.session(2681100 + index)
                engine = session.engine
                body = helper.add(engine, "Char-Rumbler", seat="B", ref="affected")
                other = helper.add(engine, "Char-Rumbler", seat="C", ref="other")
                self.assertEqual((-1, 3), helper.stats(session, body))
                effect = {
                    "op": CHARACTERISTIC_OPERATION, "schema_version": STAT_MULTIPLIER_VERSION,
                    "factor": factor, "stat": axis, "card": body.ref,
                }
                self.assertEqual((True, [body.ref]), apply_versioned_characteristic_effect(
                    engine, effect, actor="A", reason="signed characteristic change",
                ))
                self.assertEqual(result, helper.stats(session, body))
                body.counters["+1/+1"] = 1
                self.assertEqual(later, helper.stats(session, body))
                self.assertEqual((-1, 3), helper.stats(session, other))
                # A subsequent resolution must see the new value, including the counter.
                if factor == 3 and axis == "power and toughness":
                    apply_versioned_characteristic_effect(
                        engine, effect, actor="A", reason="second characteristic change",
                    )
                    self.assertEqual((-6, 30), helper.stats(session, body))
                    self.assertEqual((-1, 3), helper.stats(session, other))
