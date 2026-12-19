import json
import unittest
from dataclasses import replace
from types import SimpleNamespace as Row

from tests import test_repair287_private, test_closure273_join_vote, test_repair278_draw
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.semantic_choices.model import SemanticChoiceError


class PrivateTests(unittest.TestCase):
    def test_private_session(self):
        fx = test_repair287_private.PrivateTests()
        self.addCleanup(fx.doCleanups)
        for text, opponent in (("Each player scries 2.", None), ("Fateseal 2.", "D")):
            lib = fx.library()
            session = lib.session
            before = authoritative_state_hash(session.state)
            seen = {}
            order = ["B"] if opponent else list(lib.host.apnap_order())

            def show(principal, seat, cards):
                self.assertEqual(principal, "pilot:" + seat)
                self.assertEqual(cards, lib.top(opponent or seat))
                with self.assertRaises(GameRuleError):
                    session.packet("spectator", full=True)
                seen[seat] = cards

            def request(principal, seat, payload):
                self.assertEqual(list(seen), order)
                return principal, dict(payload["legal_actions"][0], **lib.split(seen[seat]))

            def run(**kwargs):
                return session._resolve_private_library(
                    text, lib.frame, resolved_opponent=opponent, finish=lambda: None, **kwargs)

            with self.assertRaises(SemanticChoiceError):
                run(show=show, request=lambda *_: ("spectator", {}))
            self.assertEqual(before, authoritative_state_hash(session.state))
            seen.clear()
            with self.assertRaisesRegex(GameRuleError, "rewind"):
                with lib.host.transaction():
                    saved = json.loads(json.dumps(run(show=show, request=request)))
                    raise GameRuleError("rewind")
            with self.assertRaises(SemanticChoiceError):
                run(replay=dict(saved, after="invalid"))
            self.assertEqual(before, authoritative_state_hash(session.state))
            self.assertEqual(saved, run(replay=saved))
            public = str(session.packet("spectator", full=True))
            self.assertTrue(all(ref not in public for cards in seen.values() for ref, _ in cards))
            self.assertIs(session.projector.state, session.state)

    def test_clash_spectator(self):
        fx = test_repair287_private.PrivateTests()
        self.addCleanup(fx.doCleanups)
        lib = fx.library()
        session = lib.session
        seen = []

        def ask(principal, prompt):
            with self.assertRaises(GameRuleError):
                session.packet("spectator", full=True)
            seen.append(principal)
            return principal, "D" if isinstance(prompt, tuple) else True

        finished = []
        result = session._resolve_private_clash(
            "Clash with an opponent.", "B", request=ask, finish=finished.append)
        self.assertEqual(finished, [result])
        self.assertEqual(seen, ["pilot:B", *("pilot:" + p for p, _ in result.placements)])
        self.assertEqual(result, type(result).restore(result.record()))
        self.assertNotIn("_reveal_id", str(session.packet("spectator", full=True)))

    def test_voter(self):
        from quorune.semantic_choices.vote import prepare_vote, VOTE_REGISTRY
        fx = test_closure273_join_vote.JoinTests()
        fx.setUp()
        owner = VOTE_REGISTRY.handler_for_operation("cast_vote")
        text = "Starting with target player, each player votes for 1 or 2."
        self.assertIsNone(prepare_vote(text.replace("votes", "chooses"), fx.ctx))
        prompt = prepare_vote(text, fx.ctx, vote_counts=dict.fromkeys("ABC", 2))
        previous = None
        for seat in "CAB":
            saved = fx.reload(VOTE_REGISTRY, owner, prompt)
            if previous:
                with self.assertRaises(SemanticChoiceError):
                    owner.complete(saved, previous, fx.query)
            action, = prompt.request.payload()["legal_actions"]
            previous = dict(action, votes={"vote:0": "1", "vote:1": "2"})
            result = owner.complete(saved, previous, fx.query)
            self.assertEqual(result.intents[0].actor, seat)
            if result.prepend_effects:
                step, = result.prepend_effects
                prompt = owner.prepare(step, replace(fx.ctx, actor=step["player"]))
        self.assertEqual(result.intents[0].details["tally"], ((1, 3), (2, 3)))

    def test_repair290_private_PrivateTests_discard(self):
        from quorune.connive import ConnivingObject, FixedConniveSpec, connive_effect
        from quorune.semantic_choices.connive import FixedConniveChoiceHandler
        owner = FixedConniveChoiceHandler()
        effect = dict(connive_effect(FixedConniveSpec(), card="x", player="A"),
                      _connive_stage="discard",
                      _conniver=ConnivingObject("x", "x@1", "x", "A").to_dict())
        ctx = test_repair278_draw.context(*(test_repair278_draw.card(ref, "hand") for ref in "ab"))
        prompt = owner.prepare(effect, ctx)
        saved = Row(effect=prompt.continuation_effect)
        action, = prompt.request.payload()["legal_actions"]
        reply = dict(action, cards=["a"])
        for stale in (dict(reply, choice_schema={}), dict(reply, action="pass")):
            with self.assertRaises(SemanticChoiceError):
                owner.complete(saved, stale, ctx.query)
        self.assertEqual(owner.complete(saved, reply, ctx.query).intents[0].object_refs, ("a",))

    def test_explore(self):
        from quorune.semantic_runtime.explore import ExploreSubject, prepare_batch_explore
        rows = tuple(test_repair278_draw.card(k, "battlefield", types=("creature",)) for k in "ab")
        subjects = tuple(ExploreSubject(r.object_id, r.logical_object_id, r.ref, "A", r.types)
                         for r in rows)
        ctx = test_repair278_draw.context(replace(rows[0], controller="C", phased_out=True), rows[1])
        with self.assertRaises(SemanticChoiceError):
            prepare_batch_explore(replace(ctx, actor="C"), subjects, ["a"])
        _, remaining = prepare_batch_explore(ctx, subjects, ["b"])
        self.assertEqual(remaining, subjects[:1])

    def test_villainous_session(self):
        from tests.test_villainous_choice import VillainousHostTests, PROGRAM
        fx = VillainousHostTests()
        fx.setUpClass()
        self.addCleanup(fx.doClassCleanups)
        self.addCleanup(fx.doCleanups)
        fx.setUp()
        game, _, life, hand = fx.begin_choice(PROGRAM.compile(["B", "C"], additional={"C": 1}))

        def actions():
            action, = game.packet("pilot:C", full=True)["decision"]["ctx"]["legal_actions"]
            return action["choice_schema"]["legal_values"]

        first = actions()
        self.assertTrue(game.act("pilot:C", {"action_id": "choose", "choice": first[1]}).ok)
        second = actions()
        self.assertNotIn(second[0], str(game.packet("spectator", full=True)))
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", {"action_id": "choose", "choice": first[0]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertTrue(game.act("pilot:C", {"action_id": "choose", "choice": second[0]}).ok)
        self.assertEqual(game.state.pending_decision.actors, ["B"])
        player = game.state.players["C"]
        self.assertEqual((player.life, len(player.zones["hand"])), (life - 1, hand + 1))
