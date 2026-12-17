"""Independent traces for the staged, closed 701.55 instruction."""
from dataclasses import replace
import json
import unittest

from quorune.compiler.villainous_choice import OPERATION, VillainousInstruction
from quorune.semantic_choices.context import SemanticChoiceContext, SnapshotSemanticChoiceQuery
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    SemanticChoiceContinuation, SemanticChoiceError, SemanticChoiceFrame,
)
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_choices.villainous_choice import VILLAINOUS_CHOICE_HANDLERS


EACH = ("Each player faces a villainous choice — That player loses 1 life, or "
        "that player sacrifices a creature, then that player draws a card.")
SELF = "You face a villainous choice — Draw a card, then lose 1 life, or sacrifice a creature."


class InstructionTests(unittest.TestCase):
    def setUp(self):
        self.registry = SemanticChoiceRegistry(VILLAINOUS_CHOICE_HANDLERS).freeze()
        self.owner = self.registry.handler_for_operation(OPERATION)
        self.query = SnapshotSemanticChoiceQuery(
            seat_order=("A", "B", "C", "D"), active_order=("A", "B", "D"),
            apnap_order=("D", "A", "B"),
        )

    def prepare(self, effect, actor="B"):
        context = SemanticChoiceContext(actor, "S7", "B", "Fixture", None, None, "test", 1, self.query)
        return self.owner.prepare(effect, context)

    def decision(self, effect, actor):
        prompt = self.prepare(effect, actor)
        saved = SemanticChoiceContinuation(
            self.owner.handler_id, self.owner.schema_version, "S7", prompt.continuation_effect,
            (), None, "fixture", SemanticChoiceFrame("test", 1, "S7", 2, "B"),
        )
        wire = json.loads(json.dumps(saved.to_dict(), sort_keys=True))
        owner, reloaded = self.registry.decode_continuation(wire)
        self.assertIs(self.owner, owner)
        return reloaded, prompt.request.choice.legal_values

    def test_all_repetitions_finish_before_rotating_past_departed_seat(self):
        instruction = VillainousInstruction.parse(EACH)
        counts = {"D": 2, "B": 1}
        effect = instruction.compile(additional=counts)
        counts.clear()
        current, = self.prepare(effect).auto_continue.prepend_effects
        self.assertEqual(("D", "A", "B"), current["order"])
        trace = (
            ("D", 1, 1), ("D", 2, 0), ("D", 3, 1), ("A", 1, 0), ("B", 1, 0), ("B", 2, 1),
        )
        previous = None
        for index, (seat, iteration, branch) in enumerate(trace):
            self.assertEqual((seat, iteration), (current["player"], current["iteration"]))
            self.assertNotIn("additional", current)
            saved, values = self.decision(current, seat)
            if previous is not None:
                with self.assertRaises(SemanticChoiceError):
                    self.owner.complete(saved, {"choice": previous}, self.query)
            previous = values[branch]
            effects = self.owner.complete(saved, {"choice": previous}, self.query).prepend_effects
            if index + 1 < len(trace):
                *effects, current = effects
                self.assertEqual(OPERATION, current["op"])
            if branch:
                sacrifice, draw = effects
                self.assertEqual(("choose_cards_apnap", "sacrifice", (seat,)),
                                 (sacrifice["op"], sacrifice["then"], sacrifice["players"]))
                self.assertEqual(("draw", seat), (draw["op"], draw["player"]))
            else:
                loss, = effects
                self.assertEqual(("life", seat, -1), (loss["op"], loss["player"], loss["delta"]))

    def test_controller_is_not_active_player_and_only_chosen_branch_runs(self):
        instruction = VillainousInstruction.parse(SELF)
        first, = self.prepare(instruction.compile()).auto_continue.prepend_effects
        self.assertEqual(("B",), first["order"])
        saved, values = self.decision(first, "B")
        draw, loss = self.owner.complete(saved, {"choice": values[0]}, self.query).prepend_effects
        self.assertEqual(("draw", "B", "life", "B"), (draw["op"], draw["player"], loss["op"], loss["player"]))
        with self.assertRaises(SemanticChoiceError):
            self.prepare(instruction.compile(additional={"A": 1}))

    def test_no_partial_lowering_or_default_admission(self):
        self.assertNotIn(OPERATION, default_semantic_choice_registry().operations)
        for invalid in (EACH + " Draw a card.", EACH.replace("Each player", "Each opponent"),
                        SELF.replace(", or ", " and "), SELF.replace("lose 1 life", "win the game"),
                        SELF.replace("a creature", "a creature, or draw a card"), SELF.replace("Draw a card", "")):
            with self.subTest(text=invalid), self.assertRaises(ValueError):
                VillainousInstruction.parse(invalid)

    def test_reject_hybrid_instruction_and_wrong_continuation_without_mutation(self):
        raw = VillainousInstruction.parse(EACH).compile()
        for fields in ({"additional": {"D": True}}, {"additional": {"E": 1}},
                       {"scope": "target"}, {"counts": {"B": 1}}, {"schema_version": True},
                       {"schema_version": 2}, {"branches": [["draw a card"], ["win"]]}):
            with self.subTest(fields=fields), self.assertRaises(SemanticChoiceError):
                self.prepare({**raw, **fields})
        first, = self.prepare(raw).auto_continue.prepend_effects
        saved, values = self.decision(first, "D")
        original = saved.to_dict()
        for invalid in (replace(saved, handler_id="wrong"), replace(saved, handler_version=2)):
            with self.assertRaises(SemanticChoiceError):
                self.owner.complete(invalid, {"choice": values[1]}, self.query)
        for response in (None, [], {"choice": values[1], "additional": {"D": 8}}):
            with self.assertRaises(SemanticChoiceError):
                self.owner.complete(saved, response, self.query)
        self.assertEqual(original, saved.to_dict())
