from dataclasses import asdict
import json
import unittest

from quorune.compiler.case_context_nodes import SolvedChild, case_scope
from quorune.compiler.oracle_source_text import without_ability_word_label
from quorune.model import CardInstance, PlayerState
from quorune.permanent_designations import CaseTrigger, current_solved
from quorune.zone_object_state import reset_card_after_zone_change


class CaseLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.players = {seat: PlayerState(seat, seat, life=20) for seat in "ABCD"}
        self.source = CardInstance("p1", "r1", "o1", "Case", "B", "B", "battlefield")
        self.text = "To solve — You have 20 or more life.\r\nSolved — "
        self.scope = case_scope(self.text + "{2}: Draw a card.")

    def test_exact_pair_and_residuals(self):
        for body in ("Draw a card.", "", "Solved — {2}: Draw a card.", "{2}: Draw a card.\nFlying"):
            self.assertIsNone(case_scope(self.text + body))
        for prefix in ("Solved  ", "To   solve ", "To solve  ", "VISIT  "):
            self.assertIsNone(without_ability_word_label(prefix + "— Draw a card."))
        text = self.text + "{2}: Draw a card."
        for line in text.splitlines():
            self.assertIsNone(without_ability_word_label(line))
            self.assertIsNone(case_scope(line))
        for invalid in (text.replace("20", "19"), text.replace("—", "-"), text + "\n" + text):
            self.assertIsNone(case_scope(invalid))
        span = self.scope.child_span
        self.assertEqual("Solved — {2}: Draw a card.", text[span.start:span.end])

    def test_intervening_condition_and_incarnation(self):
        for seat in "ACD":
            self.assertIsNone(self.scope.end_step(self.source, seat, players=self.players))
        for life in (19, True, 20.0):
            self.players["B"].life = life
            self.assertIsNone(self.scope.end_step(self.source, "B", players=self.players))
        self.players["B"].life = 20
        pending = self.scope.end_step(self.source, "B", players=self.players)
        self.players["B"].life = 19
        self.source.controller = "C"
        self.assertFalse(pending.resolve(self.source, players=self.players))
        self.players["B"].life = 20
        self.assertFalse(pending.resolve(None, players=self.players))
        self.source.phased_out = True
        self.assertFalse(pending.resolve(self.source, players=self.players))
        self.source.phased_out = False
        self.source.zone_change_counter += 2
        self.assertFalse(pending.resolve(self.source, players=self.players))
        self.assertFalse(current_solved(self.source))

    def test_reload_original_controller_and_all_children(self):
        pending = self.scope.end_step(self.source, "B", players=self.players)
        self.assertEqual({"logical_object_id": "p1@0", "controller": "B"}, asdict(pending))
        restored = CaseTrigger(**json.loads(json.dumps(asdict(pending))))
        self.source.controller = "D"
        self.players["D"].life = 1
        scopes = [case_scope(self.text + child.value) for child in SolvedChild]
        self.assertTrue(all(scope.available_child(self.source) is None for scope in scopes))
        self.assertTrue(restored.resolve(self.source, players=self.players))
        source = CardInstance.from_dict(self.source.to_dict())
        self.assertFalse(pending.resolve(source, players=self.players))
        self.players["D"].life = 40
        self.assertIsNone(self.scope.end_step(source, "D", players=self.players))
        self.assertEqual(list(SolvedChild), [scope.available_child(source) for scope in scopes])
        source.face_down = True
        self.assertTrue(current_solved(source))
        copy = CardInstance.from_dict({**source.to_dict(), "object_id": "p2"})
        self.assertFalse(current_solved(copy))
        reset_card_after_zone_change(source, destination="exile", stack_to_battlefield=False)
        self.assertFalse(current_solved(source))
