import unittest
from unittest.mock import patch

from tests import test_repair286_stored as stored
from quorune.semantic_runtime.executor import prepare_stack_resolution_effect


class ProjectionTests(unittest.TestCase):
    def test_resume_position(self):
        for subset in (("0",), ("0", "2")):
            with self.subTest(subset=subset):
                case = stored.StoredTests()
                case.setUp()
                offer = case.offer
                for slot in subset:
                    offer = case.resolve(case.branch(offer, slot))
                label = offer["options"][0]["label"]
                self.assertNotIn("private", label)
                for slot in subset:
                    index = int(slot)
                    self.assertIn(f"Die {index + 1} (d6): {case.before.slots[index].value}", label)
                self.assertNotIn("Die 2 ", label)
                finish = case.branch(offer, "finish")
                with (patch.object(stored.mixed.retained, "_active_dice_sources", return_value=(1, ())),
                      patch("quorune.rules.die_roll_occurrence.roll_fixed_die", return_value=3)):
                    tie = prepare_stack_resolution_effect(case.case.host, case.item, finish,
                                                          instruction_pointer=9)
                    answer = case.branch(tie, "die:1")
                    self.assertEqual(2, answer[stored.mixed.retained.SELECTION_FIELD]["pointer"])
                    self.assertIsNone(case.resolve(answer))
                    with self.assertRaises(stored.SemanticNodeError):
                        case.resolve(answer)
                self.assertEqual(case.before.revision + 1, case.case.f.read().revision)
