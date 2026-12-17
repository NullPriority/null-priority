"""Replay checks for the staged vote and villainous choice handlers."""
from dataclasses import replace
import json
import unittest

from quorune.compiler.villainous_choice import VillainousInstruction
from quorune.replacement.immutable import FrozenMap
from quorune.semantic_choices.context import ChoiceStackView, SemanticChoiceContext, SnapshotSemanticChoiceQuery
from quorune.semantic_choices.model import SemanticChoiceContinuation, SemanticChoiceError, SemanticChoiceFrame
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_choices.villainous_choice import VillainousChoice
from quorune.semantic_choices.vote import VOTE_REGISTRY, prepare_vote


class JoinTests(unittest.TestCase):
    def setUp(self):
        seats = ("A", "B", "C")
        self.stack = ChoiceStackView("s", "B", "Spell", "test", ("C",), ())
        self.query = SnapshotSemanticChoiceQuery(seats, seats, apnap_order=seats, stack_rows=(self.stack,))
        self.ctx = SemanticChoiceContext("C", "s", "B", "Spell", None, None, "test", 1, self.query)

    def reload(self, registry, owner, prompt):
        saved = SemanticChoiceContinuation(owner.handler_id, 1, "s", prompt.continuation_effect,
                                           (), None, "", SemanticChoiceFrame("test", 1, "s", 0, "B"))
        return registry.decode_continuation(json.loads(json.dumps(saved.to_dict())))[1]

    def test_resolved_ballot(self):
        text = "Starting with target player, each player votes for 1 or 2."
        self.assertIsNone(prepare_vote(text.replace("votes for", "chooses"), self.ctx))
        with self.assertRaises(SemanticChoiceError):
            prepare_vote(text, replace(self.ctx, actor="A"), target_player="A")
        prompt = prepare_vote(text, self.ctx, vote_counts={"C": 2})
        owner = VOTE_REGISTRY.handler_for_operation("cast_vote")
        saved = self.reload(VOTE_REGISTRY, owner, prompt)
        answer = {"votes": {"vote:1": "2", "vote:0": "1"}}
        with self.assertRaises(SemanticChoiceError):
            owner.complete(saved, dict(answer, action_id="pass"), self.query)
        first = owner.complete(saved, answer, self.query)
        self.assertEqual([(e.actor, e.event_code, e.details["votes"]) for e in first.intents],
                         [("C", "vote.cast", (1, 2))])
        second = owner.prepare(first.prepend_effects[0], replace(self.ctx, actor="A"))
        resumed = self.reload(VOTE_REGISTRY, owner, second)
        before = resumed.to_dict()
        pick = {"votes": {"vote:0": "2"}}
        for rows in ((), (replace(self.stack, targets=("B",)),)):
            with self.assertRaises(SemanticChoiceError):
                owner.complete(resumed, pick, replace(self.query, stack_rows=rows))
            self.assertEqual(before, resumed.to_dict())
        self.assertEqual(owner.complete(resumed, pick, self.query).intents[0].actor, "A")

    def test_sealed_round(self):
        owner = VillainousChoice()
        registry = SemanticChoiceRegistry((owner,)).freeze()
        program = VillainousInstruction.parse(
            "Each player faces a villainous choice — That player loses 1 life, or "
            "that player sacrifices a creature, then that player draws a card.")
        initial = owner.prepare(program.compile(additional={"A": 1}), replace(self.ctx, actor="B"))
        effect, = initial.auto_continue.prepend_effects
        ctx = replace(self.ctx, actor="A")
        prompt = owner.prepare(effect, ctx)
        saved = self.reload(registry, owner, prompt)
        answer = {"choice": prompt.request.choice.legal_values[1]}
        with self.assertRaises(SemanticChoiceError):
            owner.complete(saved, dict(answer, action="pass"), self.query)
        with self.assertRaises(SemanticChoiceError):
            owner.prepare({**effect, "player": "B"}, replace(ctx, actor="B"))
        rewritten = FrozenMap({**saved.effect, "counts": {"A": 1, "B": 1, "C": 1}})
        with self.assertRaises(SemanticChoiceError):
            owner.complete(replace(saved, effect=rewritten), answer, self.query)
        sacrifice, draw, again = owner.complete(saved, answer, self.query).prepend_effects
        self.assertEqual((sacrifice["then"], draw["op"], draw["private"]), ("sacrifice", "draw", True))
        self.assertEqual((again["player"], again["iteration"]), ("A", 2))
        second = owner.prepare(again, ctx)
        resumed = self.reload(registry, owner, second)
        loss, following = owner.complete(resumed, {"choice": second.request.choice.legal_values[0]},
                                         self.query).prepend_effects
        self.assertEqual((loss["delta"], following["player"]), (-1, "B"))
