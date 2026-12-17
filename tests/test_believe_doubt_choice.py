import unittest

from quorune.compiler.entry_designation_templates import entry_designation_handler
from quorune.compiler.faction_trigger_templates import faction_face_ability_compiler
from quorune.compiler.ir_model import SourceSpan
from quorune.entry_designations import EntryDesignationKind, validate_designation


LINES = (
    "As this creature enters, choose Believe or Doubt.",
    "• Believe — Whenever a nontoken creature you control dies, create a 2/2 black Horror enchantment creature token.",
    "• Doubt — At the beginning of your end step, you may return a nonland permanent you own to your hand. "
    "If you do, draw a card.",
)


class PairedChoiceTests(unittest.TestCase):
    def test_entry_is_pair_scoped(self):
        _, handler, _ = entry_designation_handler(LINES[0], source_name="Example")
        kind = EntryDesignationKind(handler["designation"])
        self.assertEqual(kind.values, ("Believe", "Doubt"))
        self.assertEqual(kind.event_field, "entry_chosen_faction")
        for value in kind.values:
            self.assertEqual(validate_designation(kind, value), value)
            self.assertEqual(validate_designation(EntryDesignationKind.FACTION, value), value)
        with self.assertRaises(ValueError):
            validate_designation(kind, "Khans")

    def test_exact_pair_only_and_no_premature_lowering(self):
        def fallback(**fields):
            return None

        def compiler(lines):
            return faction_face_ability_compiler(
                fallback, material_rows=[(line, line, SourceSpan(0, len(line), n))
                                         for n, line in enumerate(lines)], card_types=("creature",),
            )

        self.assertIs(compiler(LINES[:2]), fallback)
        self.assertIs(compiler((*LINES[:2], LINES[2].replace("own", "control"))), fallback)
        compile_line = compiler(LINES)
        for n, event, choice in ((1, "creature.dies", "Believe"), (2, "step.begin", "Doubt")):
            line = LINES[n]
            node = compile_line(line=line, span=SourceSpan(0, len(line), n), node_id=str(n), residuals=[],
                                capability_registry=None, capability_profile="commander_review")
            self.assertEqual(node.event, event)
            self.assertEqual(node.event_condition["all"][-1],
                             {"field": "source_annotation.chosen_faction", "op": "eq", "value": choice})
            self.assertFalse(node.exact)
            self.assertEqual(node.effects[0]["op"], "create_token" if n == 1 else "choose_objects")
            self.assertTrue(node.residual_ids)
