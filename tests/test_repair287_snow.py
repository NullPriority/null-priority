import unittest
from types import SimpleNamespace
from unittest.mock import patch

from quorune.characteristic_fragments import CharacteristicQuantityReduction, CharacteristicQuantitySpec
from quorune.compiler.query_characteristic_templates import query_characteristic_quantity
from quorune.engine import CommanderEngine
from quorune.mana import ManaPlanError, ManaSource, ProductionChoice, auto_plan_payment, extract_mana_modes
from quorune.mana_ability_runtime import _fixed_output_modes, payable_mana_modes
from quorune.printed_mana_cost_model import CURRENT_PRINTED_MANA_COST_VERSION, PRINTED_MANA_COST_VERSION_FIELD
from quorune.public_quantity_reductions import reduce_public_quantity


class SymbolPaths(unittest.TestCase):
    def test_repair287_snow_SymbolPaths_reference(self):
        query = query_characteristic_quantity(
            "{H} mana symbols in the mana costs of permanents you control", source_name="Generic Source"
        )
        query = CharacteristicQuantitySpec.from_dict(query.to_dict())
        self.assertEqual(("H",), query.mana_colors)
        cost = ("{W/P}{U/P}{B/P}{R/P}{G/P}{W/U/P}{W/B/P}{U/B/P}{U/R/P}"
                "{B/R/P}{B/G/P}{R/G/P}{R/W/P}{G/W/P}{G/U/P}{W/U}{2/W}{S}")
        rows = [(None, {"mana_cost": cost}, "permanent")]
        self.assertEqual(15, reduce_public_quantity(rows, query.reduction, mana_colors=query.mana_colors))
        with self.assertRaises(ValueError):
            reduce_public_quantity(rows, CharacteristicQuantityReduction.DEVOTION, mana_colors=("H",))
        for bad in ("{P}", "{H}"):
            with self.assertRaises(ValueError):
                reduce_public_quantity([(None, {"mana_cost": bad}, "")], query.reduction, mana_colors=("H",))
        self.assertIsNone(query_characteristic_quantity(
            "{H} mana symbols in the mana costs of cards in your hand", source_name="Generic Source"
        ))

    def test_zero_and_absent(self):
        host = SimpleNamespace(state=SimpleNamespace(**{
            PRINTED_MANA_COST_VERSION_FIELD: CURRENT_PRINTED_MANA_COST_VERSION
        }), card_record=lambda card: card, _mana_vector=CommanderEngine._mana_vector)
        card = SimpleNamespace(zone="hand")
        for hint in (False, True):
            with patch("quorune.rules.casting.face_queries.current_printed_cast_mana_cost", side_effect=["", "{0}"]):
                quote = CommanderEngine._compiled_printed_cost_options
                self.assertEqual(([], False), quote(host, "A", card, x_value=None, hint=hint))
                options, _ = quote(host, "A", card, x_value=None, hint=hint)
                plan = auto_plan_payment(options[0]["requirements"], ())
                self.assertFalse(plan.activations)
                self.assertFalse(any(plan.payment.values()))

    def test_repair287_snow_SymbolPaths_modes(self):
        for printed, expected in (("{2/W}", [{"C": 2}, {"W": 1}]), ("{R/P}", [{"R": 1}]),
                                  ("{3}", [{"C": 3}]), ("{S}{S}", [{"C": 2}])):
            record = SimpleNamespace(type_line="Artifact", oracle_text="{T}: Add " + printed + ".", produced_mana=())
            modes = extract_mana_modes(record)
            ability = SimpleNamespace(dynamic_mana_output=None, fixed_mana_outputs=modes + modes)
            fixed = _fixed_output_modes(ability, None)
            self.assertEqual(len(expected), len(fixed))
            self.assertEqual(fixed, payable_mana_modes(fixed))
            choice = ProductionChoice.from_modes(fixed)
            for arm in expected:
                self.assertEqual(arm, {c: n for c, n in choice.select(arm).items() if n})
            with self.assertRaises(ValueError):
                choice.select({"C": 2, "W": 1})
        self.assertFalse(any(ProductionChoice.parse("{0}").select({}).values()))

    def test_snow_source(self):
        record = SimpleNamespace(type_line="Artifact", oracle_text="{T}: Add {S}{S}.", produced_mana=())
        modes = extract_mana_modes(record)
        source = ManaSource("1", "SRC", "Source", modes, snow=True)
        plan = auto_plan_payment({"C": 1}, (source,), snow_required=1)
        self.assertEqual(1, plan.snow_payment["C"])
        ordinary = ManaSource("1", "SRC", "Source", modes)
        with self.assertRaises(ManaPlanError):
            auto_plan_payment({"C": 1}, (ordinary,), snow_required=1)
