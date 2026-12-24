from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from quorune.errors import GameRuleError
from quorune.model import CardInstance, DelayedTrigger, PlayerState, StackItem
from quorune.rules.action_catalog import _granted_actions, commit_granted_special
from quorune.semantic_runtime.action_permissions import GrantedKind, GrantedSpecial
from quorune.zone_trigger_events import ZoneTransitionKind


class GrantedSpecialTests(TestCase):
    def setUp(self):
        seats = ["A", "B", "C"]
        self.card = CardInstance("obj", "ref", "oracle", "Source", "B", "B", "battlefield")
        self.trigger = DelayedTrigger(
            "wait", "t1", "B", "Later", "obj", "step", {}, {},
            source_logical_object_id=self.card.logical_object_id,
            created_turn_sequence=4, expires_turn_sequence=4,
        )
        self.state = SimpleNamespace(
            revision=23, turn_sequence=4, priority_player="A", game_over=False,
            players={seat: PlayerState(seat, seat) for seat in seats},
            cards={"obj": self.card}, delayed_triggers=[self.trigger],
            stack=[StackItem("stack", "s1", "spell", "C", "Pending")],
        )
        self.state.players["B"].zones["battlefield"].append("obj")
        self.grant = GrantedSpecial(GrantedKind.STOP, "A", "obj", self.card.logical_object_id, "wait", 4)
        self.host = SimpleNamespace(
            state=self.state, active_seats=seats,
            turn_priority=SimpleNamespace(
                granted_special_permissions=lambda seat: (self.grant,),
                complete_special_action=Mock(),
            ),
            _check_priority=Mock(), _cost_is_affordable=Mock(return_value=True),
            _pay_for_cost=Mock(), _log=Mock(),
        )

    def response(self):
        ((_, offer),) = _granted_actions(self.host, "A").values()
        return {k: v for k, v in offer.to_dict().items() if k not in {"id", "action"}}

    def test_stop_before_deadline_only_once(self):
        other = replace(self.trigger, trigger_id="other")
        self.state.delayed_triggers.append(other)
        reply = self.response()
        commit_granted_special(self.host, seat="A", response=reply)
        self.assertFalse(DelayedTrigger.from_dict(self.trigger.to_dict()).active)
        self.assertTrue(other.active)
        with self.assertRaises(GameRuleError):
            commit_granted_special(self.host, seat="A", response=reply)
        self.host.turn_priority.complete_special_action.assert_called_once_with("A")

    def test_reject_expired_wrong_actor_and_changed_incarnation(self):
        reply = self.response()
        self.state.priority_player = "C"
        with self.assertRaises(GameRuleError):
            commit_granted_special(self.host, seat="C", response=reply)
        self.state.priority_player = "A"
        self.state.turn_sequence += 1
        with self.assertRaises(GameRuleError):
            commit_granted_special(self.host, seat="A", response=reply)
        self.state.turn_sequence -= 1
        self.card.zone_change_counter += 1
        with self.assertRaises(GameRuleError):
            commit_granted_special(self.host, seat="A", response=reply)
        self.assertTrue(self.trigger.active)
        self.host._log.assert_not_called()

    def test_paid_exception_is_per_ability_payer_and_turn(self):
        self.grant = replace(self.grant, kind=GrantedKind.IGNORE, generic=2, authority="tax")
        reply = self.response()
        self.host._cost_is_affordable.return_value = False
        with self.assertRaises(GameRuleError):
            commit_granted_special(self.host, seat="A", response=reply)
        self.host._pay_for_cost.assert_not_called()
        self.host._cost_is_affordable.return_value = True
        commit_granted_special(self.host, seat="A", response=reply)
        self.host._pay_for_cost.assert_called_once_with(
            "A", self.grant.requirements, {"auto_pay": True}, spend_context=None,
        )
        self.assertFalse(_granted_actions(self.host, "A"))
        self.state.players["A"] = PlayerState.from_dict(self.state.players["A"].to_dict())
        self.assertTrue(self.grant.ignored(self.state))
        self.assertFalse(replace(self.grant, actor="C").ignored(self.state))
        self.assertFalse(replace(self.grant, authority="second").ignored(self.state))
        self.state.turn_sequence += 1
        self.assertFalse(replace(self.grant, turn=5).ignored(self.state))

    def test_vultures_private_discard_over_spell(self):
        self.card.zone = "hand"
        self.card.owner = self.card.controller = "A"
        self.card.printed_name = "Circling Vultures"
        self.state.players["B"].zones["battlefield"].clear()
        self.state.players["A"].zones["hand"].append("obj")
        self.grant = replace(self.grant, kind=GrantedKind.DISCARD, authority="oracle")
        record = SimpleNamespace(
            oracle_id="oracle", name="Ordinary Creature",
            oracle_text="You may discard Circling Vultures any time you could cast an instant.",
        )
        self.host.card_record = lambda card: record
        self.assertFalse(_granted_actions(self.host, "A"))
        record.name = "Circling Vultures"
        reply = self.response()
        self.state.priority_player = "B"
        self.assertFalse(_granted_actions(self.host, "B"))
        self.state.priority_player = "A"
        with patch("quorune.zone_transitions.ZoneTransitionOwner.move_card") as move:
            with self.assertRaises(GameRuleError):
                commit_granted_special(self.host, seat="A", response={**reply, "actor": "C"})
            move.assert_not_called()
            commit_granted_special(self.host, seat="A", response=reply)
            self.assertEqual(move.call_args.args, ("obj", "graveyard"))
            self.assertIs(move.call_args.kwargs["transition_kind"], ZoneTransitionKind.DISCARD)
            self.assertTrue(move.call_args.kwargs["semantic_events"])
        self.assertEqual([item.ref for item in self.state.stack], ["s1"])
        self.host.turn_priority.complete_special_action.assert_called_once_with("A")

    def test_failed_payment_does_not_create_an_exception(self):
        self.grant = replace(self.grant, kind=GrantedKind.IGNORE, generic=1, authority="restriction")
        self.host._pay_for_cost.side_effect = GameRuleError("payment failed")
        with self.assertRaises(GameRuleError):
            commit_granted_special(self.host, seat="A", response=self.response())
        self.assertFalse(self.grant.ignored(self.state))
        self.host.turn_priority.complete_special_action.assert_not_called()
        self.host._log.assert_not_called()

    def test_changed_cost_and_duplicate_trigger_are_rejected(self):
        self.state.delayed_triggers.append(replace(self.trigger))
        self.assertFalse(_granted_actions(self.host, "A"))
        self.grant = replace(self.grant, kind=GrantedKind.IGNORE, generic=2, authority="tax")
        reply = self.response()
        self.assertEqual(reply, self.response())
        self.grant = replace(self.grant, generic=3)
        with self.assertRaises(GameRuleError):
            commit_granted_special(self.host, seat="A", response=reply)
        self.host._pay_for_cost.assert_not_called()

    def test_no_dispatch_or_duplicate_grants_fail_closed(self):
        self.host.turn_priority.granted_special_permissions = lambda seat: (self.grant, self.grant)
        self.assertFalse(_granted_actions(self.host, "A"))
        del self.host.turn_priority.granted_special_permissions
        self.assertFalse(_granted_actions(self.host, "A"))


class GrantedEngineTests(TestCase):
    def setUp(self):
        from common import add_fixture_permanent, load_assets, make_rules_fixture_session

        db, mishra, zimone = load_assets()
        self.addCleanup(db.close)
        session = make_rules_fixture_session(db, mishra, zimone, players=3, seed=249)
        self.session = session
        self.engine = session.engine
        state = self.engine.state
        state.phase, state.step = "precombat_main", "main"
        state.active_player = "B"
        state.stack.clear()
        state.priority_player = "A"
        self.source = add_fixture_permanent(self.engine, db, seat="B", name="Island", ref="tax01")
        self.grant = GrantedSpecial(
            GrantedKind.IGNORE, "A", self.source.object_id, self.source.logical_object_id,
            "fixture.tax", state.turn_sequence, generic=2,
        )
        # Only the missing, reviewed permission producer is substituted. Real
        # catalog, pool spending, delayed state and post-action priority run.
        producer = patch.object(
            type(self.engine.turn_priority), "granted_special_permissions",
            lambda owner, seat: (self.grant,) if seat == self.grant.actor else (),
            create=True,
        )
        producer.start()
        self.addCleanup(producer.stop)

    def advertised(self):
        from quorune.rules.action_catalog import build_priority_action_catalog

        catalog = build_priority_action_catalog(self.engine, "A")
        rows = [row for row in catalog["actions"] if row["action"] == "granted_special"]
        self.assertEqual(len(rows), 1)
        self.assertIn(self.source.ref, catalog["special_actions"])
        return {k: v for k, v in rows[0].items() if k not in {"id", "action"}}

    def test_catalog_spend_and_checkpoint(self):
        from quorune.model import GameState

        state = self.engine.state
        state.players["A"].mana_pool["U"] = 2
        state.players["C"].mana_pool["U"] = 1
        reply = self.advertised()
        self.assertEqual(self.advertised(), reply)
        commit_granted_special(self.engine, seat="A", response=reply)
        self.assertEqual(state.players["A"].mana_pool["U"], 0)
        self.assertEqual(state.players["C"].mana_pool["U"], 1)
        self.assertEqual(state.priority_player, "A")
        restored = GameState.from_dict(state.to_dict())
        self.assertTrue(self.grant.ignored(restored))
        self.assertFalse(replace(self.grant, actor="B").ignored(restored))
        self.assertFalse(replace(self.grant, actor="C").ignored(restored))
        restored.turn_sequence += 1
        self.assertFalse(replace(self.grant, turn=restored.turn_sequence).ignored(restored))

    def test_stale_fingerprint_does_not_spend(self):
        from quorune.record import authoritative_state_hash

        state = self.engine.state
        state.players["A"].mana_pool["U"] = 2
        reply = self.advertised()
        before = authoritative_state_hash(state)
        with self.assertRaises(GameRuleError):
            commit_granted_special(
                self.engine, seat="A", response={**reply, "proposal_fingerprint": "forged"},
            )
        self.assertEqual(authoritative_state_hash(state), before)

    def test_catalog_stops_only_selected_trigger(self):
        from quorune.model import GameState

        state = self.engine.state
        self.grant = replace(self.grant, kind=GrantedKind.STOP, generic=0, authority="delayed")
        trigger = DelayedTrigger(
            "delayed", "d1", "B", "Later", self.source.object_id, "step", {}, {},
            source_logical_object_id=self.source.logical_object_id,
            created_turn_sequence=state.turn_sequence, expires_turn_sequence=state.turn_sequence,
        )
        state.delayed_triggers.extend([trigger, replace(trigger, trigger_id="second", ref="d2")])
        commit_granted_special(self.engine, seat="A", response=self.advertised())
        self.assertEqual(state.priority_player, "A")
        restored = GameState.from_dict(state.to_dict())
        active = {row.trigger_id for row in restored.delayed_triggers if row.active}
        self.assertIn("second", active)
        self.assertNotIn("delayed", active)

    def test_session_expansion_retains_actor_bound_grant(self):
        self.engine.state.players["A"].mana_pool["U"] = 2
        expected = self.advertised()
        self.engine._issue_priority("A")
        request = {"action_id": expected["grant_id"]}
        action, payload, _ = self.session._expand_action_id("pilot:A", request)
        self.assertEqual(action, "granted_special")
        self.assertEqual(payload, expected)
        _, forged, _ = self.session._expand_action_id("pilot:A", {**request, "seat": "C"})
        with self.assertRaises(GameRuleError):
            commit_granted_special(self.engine, seat="A", response=forged)
        self.assertEqual(self.engine.state.players["A"].mana_pool["U"], 2)
        self.assertFalse(self.grant.ignored(self.engine.state))
