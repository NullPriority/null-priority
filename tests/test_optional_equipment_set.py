import unittest
from dataclasses import replace

from quorune.compiler.fixed_attachment_templates import optional_equipment_set_schema
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from test_fixed_attachment_actions import record


BODY = "you may attach any number of target Equipment to it."


class OptionalEquipmentSetTests(unittest.TestCase):
    def test_optional_equipment_set_schema(self):
        schema = optional_equipment_set_schema(BODY)
        self.assertEqual(schema["subtypes_any"], ["equipment"])
        self.assertNotIn("count", schema)
        self.assertEqual(schema["count_parameter"]["parameter"], "any_number")
        for near in ("Equipment you control", "Auras", "Equipment an opponent controls"):
            self.assertIsNone(optional_equipment_set_schema(BODY.replace("Equipment", near)))
        self.assertIsNone(optional_equipment_set_schema(BODY.replace("may ", "")))

    def test_armory_automaton_requires_complete_pair(self):
        card = replace(record(
            "Armory Automaton",
            "Whenever this creature enters or attacks, " + BODY
            + " (Control of the Equipment doesn't change.)",
            type_line="Artifact Creature — Construct",
        ), oracle_id="fa3335be-80b1-49d7-9809-5bef13be79f4",
            mana_cost="{3}", mana_value=3.0, power="2", toughness="2")
        result = compile_oracle_card(
            card, capability_registry=load_default_capability_registry(),
            capability_profile="commander_review",
        )
        self.assertEqual(result.status, "exact")
