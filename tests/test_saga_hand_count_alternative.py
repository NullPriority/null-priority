"""Keep the ordered hand-size fallback within its exact Saga chapter shape."""

from copy import deepcopy
import unittest

from common import minimal_card_record
from quorune.oracle_ir import compile_oracle_card
from quorune.resolution_conditions import validate_resolution_condition_instruction
from quorune.rules.capabilities import load_default_capability_registry


CHAPTER = (
    "If you have one or fewer cards in hand, draw four cards. "
    "Otherwise, scry 2, then draw two cards."
)


def compile_chapter(body):
    record = minimal_card_record(
        oracle_id="3dc88e37-8a4b-4edd-a3aa-f24ea6e13240",
        name="Careful Reading",
        mana_cost="{2}{U}",
        mana_value=3,
        type_line="Enchantment — Saga",
        oracle_text=f"I — Draw a card.\nII — {body}",
        layout="saga",
    )
    return compile_oracle_card(
        record, capability_registry=load_default_capability_registry(),
        capability_profile="commander_review",
    )


class SagaHandCountAlternativeTests(unittest.TestCase):
    def test_chapter_emits_ordered_controller_branches(self):
        ir = compile_chapter(CHAPTER)
        self.assertEqual(ir.material_residuals, ())
        chapter, = (node for node in ir.faces[0].nodes if node.event == "saga.chapter.2")
        self.assertTrue(chapter.exact and chapter.lowerable)
        self.assertIsNone(chapter.target_schema)
        wrapper, = chapter.effects
        self.assertEqual(wrapper["player"], "$controller")
        self.assertEqual(wrapper["condition"]["kind"], "controller_hand_count_at_most")
        self.assertEqual(wrapper["condition"]["amount"], 1)
        self.assertEqual(list(wrapper["effects"]), [
            {"op": "draw", "player": "$controller", "count": 4, "private": True},
        ])
        self.assertEqual(list(wrapper["otherwise_effects"]), [
            {"op": "scry", "player": "$controller", "count": 2},
            {"op": "draw", "player": "$controller", "count": 2, "private": True},
        ])

    def test_adjacent_printed_branches_keep_the_chapter_residual(self):
        for changed in (
            CHAPTER.replace("one or fewer", "two or fewer"),
            CHAPTER.replace("draw four cards", "draw three cards"),
            CHAPTER.replace("scry 2, then draw two cards", "draw two cards, then scry 2"),
        ):
            with self.subTest(text=changed):
                ir = compile_chapter(changed)
                residual, = ir.material_residuals
                self.assertEqual(residual.text, f"II — {changed}")
                self.assertTrue(any(node.event == "saga.chapter.1" and node.lowerable for node in ir.faces[0].nodes))

    def test_wrong_recipient_and_malformed_count_are_rejected(self):
        ir = compile_chapter(CHAPTER)
        chapter, = (node for node in ir.faces[0].nodes if node.event == "saga.chapter.2")
        wrapper, = chapter.effects
        for key, value in (("player", "opponent"), ("count", 2.0), ("private", 1)):
            with self.subTest(field=key):
                altered = deepcopy(wrapper)
                altered["otherwise_effects"][1][key] = value
                with self.assertRaises(ValueError):
                    validate_resolution_condition_instruction(altered)
