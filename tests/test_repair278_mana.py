import unittest

from quorune.errors import GameRuleError
from quorune.mana_activation import requested_mana_step, _consume_mana_request
from quorune.triggered_mana import (
    TRIGGERED_MANA_OPTION_FIELD, triggered_mana_selection, triggered_mana_base_response,
)


class ManaRepair(unittest.TestCase):
    def test_trigger_base_alias(self):
        key = TRIGGERED_MANA_OPTION_FIELD
        choice = triggered_mana_selection({"G": 2}, (), always=True)
        for bad in ({"G": 1, "g": 1}, None, {"G": 1}):
            with self.assertRaises(GameRuleError):
                triggered_mana_base_response({key: choice, "mana_output": bad})
        selected = triggered_mana_base_response({key: choice, "mana_output": {"G": 2}})
        self.assertEqual(selected["mana_output"]["G"], 2)

    def test_exact_payment(self):
        host = object()
        step = {"source": "land", "tap_source": True}
        with requested_mana_step(host, "A", "contribution:1", step):
            def submit(row):
                _consume_mana_request(host, "A", "contribution:1", [row], True)

            with self.assertRaises(GameRuleError):
                submit(dict(step, tap_source=1))
            submit(dict(reversed(list(step.items()))))
            with self.assertRaises(GameRuleError):
                submit(step)

    def test_replacement_order(self):
        from unittest.mock import patch
        from quorune import mana_ability_runtime as runtime

        with patch.object(runtime, "tap_mana_replacement_providers", return_value=("one",)), \
                patch.object(runtime, "_current_tap_mana_multipliers", return_value=(("double", 2),)):
            args = (None, "A", None, {"G": 1})
            selected = runtime.select_tap_mana_output(*args, planned=True)
            self.assertEqual(runtime.select_tap_mana_output(*args, selected_output=selected), selected)
            with self.assertRaises(GameRuleError):
                runtime.select_tap_mana_output(*args, selected_output={"G": True})
