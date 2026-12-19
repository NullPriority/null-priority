import json
import unittest
from unittest.mock import patch

from common import assert_fixture_replays, load_assets, make_rules_fixture_session
from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.record import authoritative_state_hash, checkpoint_envelope
from quorune.turn_step_owner import TURN_STEPS


class OrderingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.assets = load_assets()
        cls.addClassCleanup(cls.assets[0].close)

    def game(self):
        return make_rules_fixture_session(*self.assets, seed=27311, players=3)

    def issue(self, players, **extra):
        session = self.game()
        session.state.active_player = "A"
        item = StackItem("join", "S-join", "spell", "B", "Choose",
                         visibility=list("ABC"))
        session.state.stack.append(item)
        session.engine._issue_apnap_choice(
            effect={"op": "choose_cards_apnap", "players": list(players), "count": 1,
                    "zone": "hand", "then": "discard", **extra},
            continuation={"stack_ref": item.ref, "effects": [], "destination": None, "note": "test"},
        )
        session.initial_checkpoint = checkpoint_envelope(session.state)
        return session

    def pick(self, session, actor, value=None, *, ok=True):
        self.assertEqual([actor], session.state.pending_decision.actors)
        ctx = session.state.pending_decision.payload_by_actor[actor]
        value = value or ctx["options"][0]
        before = authoritative_state_hash(session.state)
        result = session.act("pilot:" + actor, {"a": "choose", "cs": [value]})
        self.assertEqual(ok, result.ok, result.summary)
        if not ok:
            self.assertEqual(before, authoritative_state_hash(session.state))
        return value

    def test_choose_order_and_fixed_rejection(self):
        rows = [{"id": "first", "seat": "A"}, {"id": "second", "seat": "A"}]
        for fixed in (False, True):
            game = self.issue("A", discard_obligations=rows, fixed_order=fixed)
            self.pick(game, "A", "second", ok=not fixed)
            ctx = game.state.pending_decision.payload_by_actor["A"]
            self.assertIn("first" if fixed else "second", ctx["prompt"])
            first = self.pick(game, "A")
            self.pick(game, "A", first, ok=False)
            self.pick(game, "A")
            assert_fixture_replays(self, game, self.assets[0], "discard-order")

    def test_restart_hidden_prefix(self):
        rows = [{"id": s, "seat": s} for s in "ABC"]
        rows.append({"id": "again", "seat": "A", "after": "B"})
        game = self.issue("ABC", discard_obligations=rows)
        ref = self.pick(game, "A")
        ctx = game.packet("pilot:B", full=True)["decision"]["ctx"]
        self.assertNotIn(ref, json.dumps(ctx))
        self.assertEqual({}, ctx["prior_public_choices"])
        self.pick(game, "B")
        self.pick(game, "A", ref, ok=False)
        self.pick(game, "A")
        self.pick(game, "C")
        assert_fixture_replays(self, game, self.assets[0], "restart")

    def test_unrelated_concession(self):
        game = self.issue("AB")
        prompt = game.state.pending_decision
        result = game.act("pilot:C", {"action": "concede_self", "confirm_concede": True,
                                      "decision_id": prompt.decision_id})
        self.assertTrue(result.ok, result.summary)
        self.assertNotIn("C", game.engine.active_seats)
        self.assertIsNone(game.engine.permissions.capability_for("pilot:C"))
        self.pick(game, "A")
        self.pick(game, "B")
        assert_fixture_replays(self, game, self.assets[0], "departure")

    def test_public_pool_and_wrong_actor(self):
        for automatic in (True, False):
            engine = self.game().engine
            state = engine.state
            state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
            engine._enter_step()
            state.players["A"].mana_pool.update(U=1, G=2)
            with self.assertRaises(GameRuleError):
                engine._pass_priority("B", automatic=automatic)
            self.assertFalse(any(e.code == "priority.pass" for e in state.events))
            engine._pass_priority("A", automatic=automatic)
            event, = [e for e in state.events if e.code == "priority.pass"]
            self.assertEqual("A passed priority. Unspent mana: 1 U, 2 G.", event.summary)
            self.assertIn("C", event.visibility)
            self.assertEqual("B", state.priority_player)

    def test_priority_waits_for_stabilization(self):
        engine = self.game().engine
        owner = engine.turn_priority
        trace = []
        def stabilize():
            trace.append("stabilize")
            return len(trace) == 1
        with patch.object(engine, "_stabilize", side_effect=stabilize), patch.object(
            owner, "grant_stabilized_priority", side_effect=trace.append
        ):
            owner.grant_priority("A")
            self.assertEqual(["stabilize"], trace)
            owner.grant_priority("B")
            self.assertEqual(["stabilize", "stabilize", "B"], trace)

    def test_resolving_controller_orders_real_object(self):
        from quorune.semantic_choices.simultaneous_movement import IndividualAction, order_individual_actions

        game = self.game()
        game.state.active_player = "A"
        game.engine.create_token("A", name="Bear", quantity=1, characteristics={
            "type_line": "Creature", "power": "2", "toughness": "2",
        })
        card = game.state.cards[game.state.players["A"].zones["battlefield"][-1]]
        item = StackItem("tie", "S-tie", "spell", "B", "Order", visibility=list("ABC"),
                         context={"currently_resolving": True})
        game.state.stack.append(item)
        player, obj, later = IndividualAction("A"), IndividualAction("A", card.ref), IndividualAction("C")
        args = dict(stack_ref=item.ref, ordered_ties=(obj, player))
        with self.assertRaises(GameRuleError):
            order_individual_actions(game.engine, (later, player, obj), chooser="A", **args)
        self.assertEqual((obj, player, later), order_individual_actions(
            game.engine, (later, player, obj), chooser="B", **args,
        ))
