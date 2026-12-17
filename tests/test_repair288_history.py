from unittest import TestCase
from types import SimpleNamespace

from common import load_assets
from quorune.commander import initial_commander_state
from quorune.engine import CommanderEngine
from quorune.errors import GameRuleError
from quorune.model import GameConfig, StackItem
from quorune.record import authoritative_state_hash
from quorune.session import CommanderSession
from quorune.variant_setup import Profile, Seat, VariantSetup


class HistoryTests(TestCase):
    def test_deal_and_rollback(self):
        db, one, two = load_assets()
        self.addCleanup(db.close)
        decks = dict(A=one, B=two, C=one, D=two)
        parent = initial_commander_state(db, decks, config=GameConfig(seed=16))
        parent.stack.append(StackItem("saved", "S1", "ability", "B", "Resolving",
                                      context={"currently_resolving": True}))
        plan = VariantSetup.resolve(Profile.COMMANDER, tuple(Seat(s) for s in decks), 16)
        session = CommanderSession(db, CommanderEngine(db, parent), SimpleNamespace())
        original = authoritative_state_hash(parent)
        hands = []

        def drive(child):
            with self.assertRaises(GameRuleError):
                session.next_task()
            self.assertNotEqual(child.state.game_id, parent.game_id)
            self.assertFalse(child.state.stack)
            self.assertIsNotNone(child.state.pending_decision)
            hand = tuple(child.state.players["A"].zones["hand"])
            self.assertEqual(len(hand), 7)
            self.assertTrue(set(hand) <= set(parent.players["A"].zones["library"]))
            hands.append(hand)
            return child.state

        for _ in range(2):
            with self.assertRaisesRegex(GameRuleError, "driver result"):
                session._resolve_subgame(plan, stack_id="saved", seed=25, drive=drive,
                                         finish=self.fail, release=self.fail)
            self.assertFalse(session._subgame_active)
            self.assertEqual(authoritative_state_hash(session.state), original)
            self.assertIs(session.projector.state, session.state)
        self.assertEqual(hands[0], hands[1])

    def test_private_choice_stale_concession(self):
        from tests.test_closure273_join_ordering import OrderingTests

        class Harness(OrderingTests):
            pass

        Harness.setUpClass()
        self.addCleanup(Harness.doClassCleanups)
        fixture = Harness()
        game = fixture.issue("AB")
        fixture.pick(game, "A")
        before = authoritative_state_hash(game.state)
        command = dict(action="concede_self", confirm_concede=True, decision_id="foreign")
        self.assertFalse(game.act("pilot:C", command).ok)
        self.assertEqual(authoritative_state_hash(game.state), before)
        command["decision_id"] = game.state.pending_decision.decision_id
        self.assertTrue(game.act("pilot:C", command).ok)
        self.assertNotIn("C", game.engine.active_seats)
        self.assertFalse(game.act("pilot:C", command).ok)

    def test_spectator_overload_projection(self):
        from tests.test_fixed_overload import FixedOverloadRuntimeTests

        class Harness(FixedOverloadRuntimeTests):
            pass

        Harness.setUpClass()
        self.addCleanup(Harness.tearDownClass)
        fixture = Harness()
        for paid, word in ((True, "each"), (False, "target")):
            with self.subTest(paid=paid):
                session = fixture.session(70296002)
                source = fixture.add(session.engine, "Electrickery", zone="hand", ref="public-spell")
                target = fixture.add(session.engine, "Llanowar Elves", seat="B", ref="public-target")
                fixture.assert_closed(session, source)
                fixture.prepare(session, mana={"R": 1, "C": 1})
                fixture.checkpoint(session)
                if paid:
                    fixture.cast_overloaded(session, source)
                else:
                    fixture.cast(session, "A", source, [target.ref])
                before = authoritative_state_hash(session.state)
                row, = session.packet("spectator", full=True)["state"]["stack"]
                self.assertIn(f"to {word} creature", row.get("o", "" if paid else session.engine.card_record(source).oracle_text))
                self.assertIn("to target creature", session.engine.card_record(source).oracle_text)
                self.assertEqual(before, authoritative_state_hash(session.state))
