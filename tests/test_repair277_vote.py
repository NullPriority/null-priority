import json
import unittest
from types import SimpleNamespace

from quorune.compiler.vote import compile_vote
from quorune.errors import GameRuleError
from quorune.semantic_choices.engine_coordination import _require_round_responder
from quorune.semantic_choices.clash import SUSPEND_CLASH, resolve_clash
from tests import test_vote, test_villainous_choice, test_clash


class RoundTests(unittest.TestCase):
    def check_actor(self, fixture, saved, player):
        for actors in [(player,), ("wrong",), (player, "wrong")]:
            decision = SimpleNamespace(actors=actors, responses=dict.fromkeys(actors, {}))
            if actors == (player,):
                _require_round_responder(fixture.handler, saved, decision)
            else:
                with self.assertRaises(GameRuleError):
                    _require_round_responder(fixture.handler, saved, decision)

    def test_vote(self):
        fixture = test_vote.VoteTests()
        fixture.setUp()
        effect = compile_vote("Starting with target player, each player votes for 0 or 2.",
                              controller="b", target_player="c", vote_counts={"c": 2})
        for seat in ("c", "a", "b"):
            _, saved = fixture.prepare(effect, actor=seat)
            self.check_actor(fixture, saved, seat)
            votes = {"vote:0": "2"}
            if seat == "c":
                votes["vote:1"] = "0"
            result = fixture.handler.complete(saved, {"votes": votes}, fixture.query)
            if result.prepend_effects:
                effect, = result.prepend_effects
        self.assertEqual(result.intents[0].details["tally"], ((0, 1), (2, 3)))

    def test_villainous(self):
        fixture = test_villainous_choice.VillainousChoiceTests()
        fixture.setUp()
        effect = fixture.start()
        for seat, index in (("C", 0), ("C", 1), ("A", 0)):
            prompt = fixture.prepare(effect, seat)
            saved = fixture.saved(prompt)
            self.check_actor(fixture, saved, seat)
            result = fixture.handler.complete(
                saved, {"choice": prompt.request.choice.legal_values[index]}, fixture.query)
            self.assertEqual(len(result.prepend_effects), 2 + index)
            effect = result.prepend_effects[-1]
        self.assertEqual(effect["player"], "B")

    def test_repair277_vote_RoundTests_clash(self):
        fixture = test_clash.ClashTests()
        fixture.setUpClass()
        self.addCleanup(fixture.doClassCleanups)
        host = fixture.game()
        fixture.place(host, "B", "Seedborn Muse")
        fixture.place(host, "D", "Arcane Signet")
        before = list(fixture.library(host, "B"))
        args = (host, "Clash with an opponent.", "D")
        paused = resolve_clash(*args, choose_opponent=lambda *_: "B",
                               choose_bottom=lambda p: True if p.player == "B" else SUSPEND_CLASH)
        self.assertEqual(before, fixture.library(host, "B"))
        self.assertEqual(paused.prompt.player, "D")
        saved = json.loads(json.dumps(paused.private_state))
        with self.assertRaises(GameRuleError):
            resolve_clash(*args, pending={**saved, "placements": []}, choose_bottom=self.fail)
        outcome = resolve_clash(*args, pending=saved, choose_bottom=lambda p: False)
        self.assertEqual(outcome.placements, (("B", True), ("D", False)))
        self.assertEqual(outcome.winner, "B")
        self.assertEqual(fixture.library(host, "B")[0], before[-1])
