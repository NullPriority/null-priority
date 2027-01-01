"""Compiler fixtures for exact owner-zone conditions and paired library actions."""

import unittest

from quorune.carddb import CardRecord
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry


def _record(text, *, transform=False):
    face = {
        "name": "Test Observer",
        "type_line": "Enchantment" if transform else "Creature",
        "mana_cost": "{1}{U}",
        "oracle_text": text,
        "colors": ["U"],
    }
    if transform:
        faces = (
            face,
            {
                "name": "Test Reward",
                "type_line": "Artifact",
                "mana_cost": "",
                "oracle_text": "",
                "colors": ["U"],
            },
        )
    else:
        faces = ()
    return CardRecord(
        oracle_id="fixture:timing-condition",
        name="Test Observer // Test Reward" if transform else "Test Observer",
        mana_cost=face["mana_cost"],
        mana_value=2,
        type_line=face["type_line"],
        oracle_text=text,
        power=None if transform else "1",
        toughness=None if transform else "1",
        loyalty=None,
        defense=None,
        colors=("U",),
        color_identity=("U",),
        keywords=(),
        produced_mana=(),
        layout="transform" if transform else "normal",
        released_at="2026-01-01",
        legalities={"commander": "legal"},
        faces=faces,
        raw={},
    )


class TimingConditionCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.capabilities = load_default_capability_registry()

    def _compile(self, text, *, transform=False):
        return compile_oracle_card(
            _record(text, transform=transform),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )

    def test_controller_graveyard_count_uses_printed_threshold_and_source_transform(self):
        printed = (
            "At the beginning of your end step, if eight or more cards are in your "
            "graveyard, transform this enchantment."
        )
        ir = self._compile(printed, transform=True)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = (node for node in ir.faces[0].nodes if node.event == "step.begin")
        step, guard = trigger.event_condition["all"]
        self.assertEqual(step, {"all": [
            {"field": "player", "op": "eq", "value": "$source.controller"},
            {"field": "step", "op": "eq", "value": "end_step"},
        ]})
        self.assertEqual((guard["field"], guard["op"], guard["value"]),
                         ("fixed_public_state_condition", "truthy", True))
        condition = guard["condition"]
        self.assertEqual((condition["kind"], condition["amount"]), ("query_count_at_least", 8))
        self.assertEqual(condition["quantity"]["scope"], "controller_zone")
        self.assertEqual(condition["quantity"]["query"]["zones"], ["graveyard"])
        self.assertIs(condition["quantity"]["query"]["token"], False)
        self.assertEqual(trigger.effects, ({
            "op": "transform",
            "card": "$source.zone_object",
            "expected_transform_count": "$source.transform_count",
        },))
        neighbor = printed.replace("your graveyard", "shared graveyards")
        self.assertNotEqual("exact", self._compile(neighbor, transform=True).status)

    def test_source_boost_subscribes_to_each_committed_controller_library_action(self):
        printed = "Whenever you scry or surveil, this creature gets +1/+1 until end of turn."
        ir = self._compile(printed)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = (node for node in ir.faces[0].nodes if node.event == "player.scried")
        self.assertEqual(trigger.event_condition, {
            "event_subscriptions": [
                {"event": event, "condition": {
                    "field": "player", "op": "eq", "value": "$source.controller",
                }}
                for event in ("player.scried", "player.surveilled")
            ],
        })
        self.assertIsNone(trigger.trigger_limit)
        self.assertIsNone(trigger.target_schema)
        self.assertEqual(trigger.effects, ({
            "op": "apply_source_characteristics_until_end_of_turn",
            "card": "$source.zone_object",
            "power": 1,
            "toughness": 1,
            "keywords": [],
            "base_power": None,
            "base_toughness": None,
            "set_card_types": None,
            "set_colors": None,
            "set_subtypes": None,
        },))
        for neighbor in (
            printed.replace("you scry or surveil", "an opponent scries or surveils"),
            printed.replace("this creature gets", "another creature gets"),
        ):
            with self.subTest(neighbor=neighbor):
                self.assertNotEqual("exact", self._compile(neighbor).status)


if __name__ == "__main__":
    unittest.main()
