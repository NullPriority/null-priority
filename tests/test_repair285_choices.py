import json
import unittest
from dataclasses import replace

from quorune.compiler.vote import compile_vote
from quorune.semantic_choices.context import ChoiceStackView
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.context import SemanticSourceContext
from tests import test_vote, test_villainous_choice


class BoundRounds(unittest.TestCase):
    def test_target_ballot_replay(self):
        fixture = test_vote.VoteTests()
        fixture.setUp()
        row = ChoiceStackView("stack1", "b", "Vote", "test.vote", ("c",), ())
        origin = SemanticSourceContext("stack1", "private-id", "private-incarnation")
        query = fixture.query = replace(fixture.query, stack_rows=(row,), resolution_source=origin)
        text = test_vote.WORDS.replace("Starting with you", "Starting with target player")
        effect = compile_vote(text, controller="b", target_player="c", vote_counts={"c": 2})
        public, first = fixture.prepare(effect)
        self.assertNotIn("private-", repr(public))
        ballot = {"votes": {"vote:1": "grace", "vote:0": "condemnation"}}
        result = fixture.handler.complete(first, ballot, query)
        self.assertEqual(len(result.intents), 1)
        following, = result.prepend_effects
        self.assertEqual(following["player"], "a")
        _, second = fixture.prepare(following)
        handler, restored = fixture.registry.decode_continuation(json.loads(json.dumps(second.to_dict())))
        answer = {"votes": {"vote:0": "grace"}}
        expected = handler.complete(second, answer, query)
        for stale in (replace(query, stack_rows=()),
                      replace(query, resolution_source=replace(origin, logical_object_id="different")),
                      replace(query, stack_rows=(replace(row, modes=("changed",)),))):
            with self.assertRaises(SemanticChoiceError):
                handler.complete(restored, answer, stale)
            with self.assertRaises(SemanticChoiceError):
                fixture.prepare(following, query=stale)
        self.assertEqual(expected, handler.complete(restored, answer, query))

    def test_copy_rebound_between_branches(self):
        fixture = test_villainous_choice.VillainousChoiceTests()
        fixture.setUp()
        row = ChoiceStackView("S1", "A", "Fixture", "test", (), (), copy_source={"ref": "old"})
        query = fixture.query = replace(fixture.query, stack_rows=(row,))
        prompt = fixture.prepare(fixture.start(), "C")
        saved = fixture.saved(prompt)
        answer = {"choice": prompt.request.choice.legal_values[1]}
        effects = fixture.handler.complete(saved, answer, query).prepend_effects
        self.assertEqual(effects[-1]["iteration"], 2)
        self.assertEqual(effects[-1]["player"], "C")
        fixture.prepare(effects[-1], "C")
        fixture.query = replace(query, stack_rows=(replace(row, copy_source={"ref": "new"}),))
        with self.assertRaises(SemanticChoiceError):
            fixture.handler.complete(saved, answer, fixture.query)
        with self.assertRaises(SemanticChoiceError):
            fixture.prepare(effects[-1], "C")
