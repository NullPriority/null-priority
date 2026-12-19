from types import SimpleNamespace
from unittest import TestCase

from quorune.errors import GameRuleError
from quorune.mana import (
    ManaPlanError, ManaSource, ProductionChoice, auto_plan_payment, extract_mana_modes, parsed_cost,
)
from quorune.mana_ability_runtime import land_mana_outputs, select_tap_mana_output
from quorune.mana_symbol_counts import colored_mana_symbol_count
from quorune.util import mana_cost_to_vector


class Symbols(TestCase):
    def modes(self, effect):
        return extract_mana_modes(SimpleNamespace(
            type_line="Artifact", oracle_text="{T}: " + effect, produced_mana=("G",),
        ))

    def test_repair281_cost_Symbols_printed(self):
        for text in ("{G}junk", "{W/W}", "{Z}", "{00}", "{H}", "{U/W}", "{G}, {T}"):
            with self.assertRaises(ValueError):
                mana_cost_to_vector(text, printed=True)
            with self.assertRaises(ManaPlanError):
                parsed_cost(text)
        self.assertEqual(["T"], mana_cost_to_vector("{G}, {T}")[1])
        self.assertEqual(["W/U", "C/R", "S"], mana_cost_to_vector("{W/U}{C/R}{S}", printed=True)[1])

    def test_repair281_cost_Symbols_reference(self):
        colors = "W U B R G W/U W/B U/B U/R B/R B/G R/G R/W G/W G/U".split()
        text = "".join("{" + color + "/P}" for color in colors)
        self.assertEqual(15, colored_mana_symbol_count(text + "{W/U}", ("H",)))
        self.assertEqual(1, colored_mana_symbol_count("{W/U/P}", ("H", "W", "U")))
        for text in ("{P}", "{H}", "{R/B/P}", "{W/U/P}junk"):
            with self.assertRaises(ValueError):
                colored_mana_symbol_count(text, ("H",))

    def test_repair281_cost_Symbols_outputs(self):
        for text, alternatives in (
            ("{3}", [{"C": 3}]), ("{S}{S}", [{"C": 2}]), ("{R/P}", [{"R": 1}]),
            ("{2/W}", [{"C": 2}, {"W": 1}]), ("{W}, {U}, or {G}", [{"W": 1}, {"U": 1}, {"G": 1}]),
        ):
            modes = self.modes("Add " + text + ".")
            expected = [ProductionChoice.parse(text).select(row) for row in alternatives]
            self.assertCountEqual(expected, [dict(mode.bundle) for mode in modes])
            for row in expected:
                self.assertEqual(row, select_tap_mana_output(None, "A", None, row, planned=True))
                self.assertEqual(row, select_tap_mana_output(None, "A", None, row))
        for text in ("{G}junk", "{G} or {G}", "{G} or {U}, {R}", "{W/W}", "{0}"):
            self.assertFalse(self.modes("Add " + text + "."))
        with self.assertRaises(ValueError):
            ProductionChoice.parse("{2/W}").select({"C": 2, "W": 1})

    def test_repair281_cost_Symbols_replacement(self):
        for invalid in ({"G": True}, {"G": 1, "g": 1}, {"S": 1}):
            with self.assertRaises(GameRuleError):
                land_mana_outputs(invalid, (2,), 1)
            with self.assertRaises(GameRuleError):
                select_tap_mana_output(None, "A", None, invalid)

    def test_zero(self):
        self.assertFalse(any(auto_plan_payment(parsed_cost("{0}"), ()).payment.values()))
        self.assertEqual(2, parsed_cost("{0}", 2)["GENERIC"])
        with self.assertRaises(ManaPlanError):
            parsed_cost("", 2)

    def test_repair281_cost_Symbols_snow(self):
        modes = self.modes("Add {S}{S}.")
        for snow in (False, True):
            source = ManaSource("id", "ref", "name", modes, snow=snow)
            if snow:
                plan = auto_plan_payment(parsed_cost("{0}"), (source,), snow_required=2)
                self.assertEqual(2, plan.snow_payment["C"])
            else:
                with self.assertRaises(ManaPlanError):
                    auto_plan_payment(parsed_cost("{0}"), (source,), snow_required=2)

    def test_repair281_cost_Symbols_target(self):
        self.assertTrue(self.modes("Add {G}."))
        self.assertFalse(self.modes("Add {G}. Untap target creature."))
