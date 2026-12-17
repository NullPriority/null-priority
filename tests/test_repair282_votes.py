import json
import unittest
from dataclasses import replace

from quorune.compiler.vote import compile_vote
from quorune.errors import GameRuleError
from quorune.semantic_choices.clash import SUSPEND_CLASH, resolve_clash
from quorune.semantic_choices.context import ChoiceStackView
from quorune.semantic_choices.model import SemanticChoiceError
from tests import test_vote, test_villainous_choice, test_clash


class RoundTests(unittest.TestCase):
    def check_source(self, fixture, saved, response, source):
        handler, restored = fixture.registry.decode_continuation(json.loads(json.dumps(saved.to_dict())))
        expected = handler.complete(saved, response, fixture.query)
        self.assertEqual(expected, handler.complete(restored, response, fixture.query))
        for rows in ((), (source, source), (replace(source, controller="other"),),
                     (replace(source, semantic_key="other"),)):
            with self.assertRaises(SemanticChoiceError):
                handler.complete(restored, response, replace(fixture.query, stack_rows=rows))

    def test_vote_source(self):
        fixture = test_vote.VoteTests()
        fixture.setUp()
        source = ChoiceStackView("stack1", "b", "Vote", "test.vote", (), ())
        fixture.query = replace(fixture.query, stack_rows=(source,))
        _, saved = fixture.prepare(compile_vote(test_vote.WORDS, controller="b", vote_counts={"b": 2}))
        self.check_source(fixture, saved, {"votes": {"vote:0": "grace", "vote:1": "grace"}}, source)

    def test_villainous_source(self):
        fixture = test_villainous_choice.VillainousChoiceTests()
        fixture.setUp()
        source = ChoiceStackView("S1", "A", "Fixture", "test", (), ())
        fixture.query = replace(fixture.query, stack_rows=(source,))
        prompt = fixture.prepare(fixture.start(), "C")
        self.check_source(fixture, fixture.saved(prompt),
                          {"choice": prompt.request.choice.legal_values[1]}, source)

    def test_clash_consumption(self):
        fixture = test_clash.ClashTests()
        fixture.setUpClass()
        self.addCleanup(fixture.doClassCleanups)
        host = fixture.game()
        fixture.place(host, "B", "Seedborn Muse")
        fixture.place(host, "D", "Arcane Signet")
        args = (host, "  CLASH with an opponent. ", "D")
        pause = resolve_clash(*args, choose_opponent=lambda *_: "B", choose_bottom=lambda _: SUSPEND_CLASH)
        self.assertNotIn("private_state", repr(pause))
        saved = json.loads(json.dumps(pause.private_state))
        result = resolve_clash(*args, pending=saved, choose_bottom=lambda _: False)
        self.assertEqual(result.winner, "B")
        self.assertEqual(result.placements, (("B", False), ("D", False)))
        count = len(host.state.events)
        with self.assertRaises(GameRuleError):
            resolve_clash(*args, pending=saved, choose_bottom=self.fail)
        self.assertEqual(count, len(host.state.events))
