import json
import unittest
from dataclasses import replace

from tests import test_impl247_27, test_closure273_join_vote
from quorune.compiler.villainous_choice import VillainousInstruction
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.semantic_choices.clash import SUSPEND_CLASH, resolve_clash
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_choices.villainous_choice import VillainousChoice
from quorune.semantic_choices.vote import VOTE_REGISTRY, prepare_vote


class PrivateTests(unittest.TestCase):
    def library(self):
        fx = test_impl247_27.LibraryInstructionTests()
        fx.setUpClass()
        self.addCleanup(fx.doClassCleanups)
        fx.setUp()
        return fx

    def test_scope_and_resume(self):
        fx = self.library()
        args = (fx.host, "Clash with an opponent.", "B")
        before = authoritative_state_hash(fx.host.state)

        def rivals():
            fx.host.state.players["C"].life += 1
            yield "D"

        def begin(opponents):
            return resolve_clash(*args, opponents=opponents, choose_opponent=lambda *_: "D",
                                 choose_bottom=lambda _: SUSPEND_CLASH)

        with self.assertRaisesRegex(GameRuleError, "scoping"):
            begin(rivals())
        self.assertEqual(before, authoritative_state_hash(fx.host.state))
        saved = json.loads(json.dumps(begin(("D",)).private_state))
        fx.host.state.players["C"].life += 1
        with self.assertRaisesRegex(GameRuleError, "resolution state"):
            resolve_clash(*args, pending=saved, choose_bottom=self.fail)
        fx.host.state.players["C"].life -= 1
        result = resolve_clash(*args, pending=saved, choose_bottom=lambda _: True)
        self.assertEqual(len(result.placements), 2)
        self.assertEqual(result, type(result).restore(result.record()))

    def test_private_route(self):
        fx = self.library()
        for text, kwargs in (("Each player scries 2.", {}),
                             ("Fateseal 2.", {"resolved_opponent": "D"})):
            current = fx.begin(text, **kwargs)
            before = fx.libraries()
            order = ["B"] if kwargs else list(fx.host.apnap_order())
            shown = {}

            def show(principal, seat, cards):
                self.assertEqual(principal, "pilot:" + seat)
                self.assertEqual(cards, fx.top("D" if kwargs else seat))
                shown[seat] = cards

            def answer(principal, seat, payload):
                self.assertEqual(list(shown), order)
                self.assertEqual(before, fx.libraries())
                action, = payload["legal_actions"]
                return principal, dict(action, **fx.split(shown[seat]))

            with self.assertRaisesRegex(SemanticChoiceError, "responder"):
                current.resolve_authenticated(fx.host, show=show, request=lambda p, s, data:
                                              answer("pilot:spectator" if s == order[-1] else p, s, data))
            self.assertEqual(before, fx.libraries())
            shown.clear()
            current.resolve_authenticated(fx.host, show=show, request=answer)
            for seat in ("D",) if kwargs else order:
                before[seat].insert(0, before[seat].pop())
            self.assertEqual(before, fx.libraries())

    def test_round_actions(self):
        fx = test_closure273_join_vote.JoinTests()
        fx.setUp()
        vote = prepare_vote("Starting with target player, each player votes for 1 or 2.",
                            fx.ctx, vote_counts={"C": 2})
        villain = VillainousChoice()
        program = VillainousInstruction.parse(
            "Each player faces a villainous choice — That player loses 1 life, or "
            "that player sacrifices a creature, then that player draws a card.")
        initial = villain.prepare(program.compile(additional={"A": 1}), replace(fx.ctx, actor="B"))
        prompt = villain.prepare(initial.auto_continue.prepend_effects[0], replace(fx.ctx, actor="A"))
        for registry, owner, prepared, pick in (
            (VOTE_REGISTRY, VOTE_REGISTRY.handler_for_operation("cast_vote"), vote,
             {"votes": {"vote:0": "1", "vote:1": "2"}}),
            (SemanticChoiceRegistry((villain,)).freeze(), villain, prompt,
             {"choice": prompt.request.choice.legal_values[1]}),
        ):
            saved = fx.reload(registry, owner, prepared)
            action, = prepared.request.payload()["legal_actions"]
            for change in ({"id": "pass"}, {"choice_schema": {}}, {"player": "A"}):
                with self.assertRaises(SemanticChoiceError):
                    owner.complete(saved, {**action, **pick, **change}, fx.query)
            result = owner.complete(saved, {**action, **pick}, fx.query)
            self.assertEqual(result, owner.complete(saved, pick, fx.query))
            if owner is villain:
                sacrifice, draw, again = result.prepend_effects
                self.assertEqual((sacrifice["then"], draw["op"], again["iteration"]),
                                 ("sacrifice", "draw", 2))
            else:
                self.assertEqual(result.intents[0].details["votes"], (1, 2))
