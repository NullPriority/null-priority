import unittest
from dataclasses import replace

from tests import test_impl247_27, test_closure273_join_vote
from quorune.compiler.villainous_choice import VillainousInstruction
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import FrozenMap
from quorune.semantic_choices.clash import resolve_clash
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

    def incompatible(self, saved):
        self.assertEqual(saved["_checkpoint_version"], 2)
        old = dict(saved)
        del old["_checkpoint_version"]
        yield old
        for version in (True, 1, "2", 3):
            yield dict(old, _checkpoint_version=version)

    def test_repair286_private_PrivateTests_window(self):
        fx = self.library()
        for text, kwargs in (("Each player scries 2.", {}),
                             ("Fateseal 2.", {"resolved_opponent": "D"})):
            current = fx.begin(text, **kwargs)
            saved = current.private_checkpoint(fx.host)
            for bad in self.incompatible(saved):
                with self.assertRaisesRegex(SemanticChoiceError, "checkpoint version"):
                    current.restore(fx.host, bad)
                self.assertEqual(current.private_checkpoint(fx.host), saved)
            current.restore(fx.host, saved)
            before = authoritative_state_hash(fx.host.state)

            class Lazy(dict):
                def __getitem__(self, key):
                    fx.host.state.players["A"].life += 1
                    return super().__getitem__(key)

            def decide(seat, payload):
                self.assertNotIn("_checkpoint_version", str(payload))
                return Lazy(fx.split(fx.top("D" if kwargs else seat)))

            with self.assertRaisesRegex(SemanticChoiceError, "Game changed"):
                current.resolve(fx.host, show=lambda *_: None, decide=decide)
            self.assertEqual(before, authoritative_state_hash(fx.host.state))
            self.assertEqual(current.private_checkpoint(fx.host), saved)

    def test_repair286_private_PrivateTests_clash(self):
        fx = self.library()
        before = authoritative_state_hash(fx.host.state)

        def corrupt(prompt):
            object.__setattr__(prompt, "player", "A")
            return True

        def play(callback):
            return resolve_clash(fx.host, "Clash with an opponent.", "B",
                                 choose_opponent=lambda *_: "D", choose_bottom=callback)

        with self.assertRaisesRegex(GameRuleError, "prompt changed"):
            play(corrupt)
        self.assertEqual(before, authoritative_state_hash(fx.host.state))
        result = play(lambda _: True)
        self.assertEqual(result.winner, type(result).restore(result.record()).winner)

    def test_rounds(self):
        fx = test_closure273_join_vote.JoinTests()
        fx.setUp()
        vote = prepare_vote("Starting with target player, each player votes for 1 or 2.", fx.ctx)
        villain = VillainousChoice()
        program = VillainousInstruction.parse(
            "Each player faces a villainous choice — That player loses 1 life, or "
            "that player sacrifices a creature, then that player draws a card.")
        initial = villain.prepare(program.compile(additional={"A": 1}), replace(fx.ctx, actor="B"))
        ctx = replace(fx.ctx, actor="A")
        prompt = villain.prepare(initial.auto_continue.prepend_effects[0], ctx)
        for registry, owner, request, context, answer in (
            (VOTE_REGISTRY, VOTE_REGISTRY.handler_for_operation("cast_vote"), vote, fx.ctx,
             {"votes": {"vote:0": "1"}}),
            (SemanticChoiceRegistry((villain,)).freeze(), villain, prompt, ctx,
             {"choice": prompt.request.choice.legal_values[0]}),
        ):
            saved = fx.reload(registry, owner, request)
            self.assertNotIn("_checkpoint_version", str(request.request.payload()))
            for bad in self.incompatible(saved.effect):
                with self.assertRaisesRegex(SemanticChoiceError, "checkpoint version"):
                    owner.prepare(FrozenMap(bad), context)
                with self.assertRaisesRegex(SemanticChoiceError, "checkpoint version"):
                    owner.complete(replace(saved, effect=FrozenMap(bad)), answer, fx.query)
            following, = owner.complete(saved, answer, fx.query).prepend_effects[-1:]
            self.assertEqual(following["_checkpoint_version"], 2)
