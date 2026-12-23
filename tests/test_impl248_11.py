"""November CR 101.4a, b and e, exercised at the pilot boundary."""

import json
import unittest

from common import assert_fixture_replays, load_assets, make_rules_fixture_session
from quorune import CommanderSession, GameConfig
from quorune.model import StackItem
from quorune.record import authoritative_state_hash, checkpoint_envelope
from native_database_fixture import native_database_teardown


class ApnapVisibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.first, cls.second = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def round_session(self, *, hand, flag=True, skip=None):
        session = make_rules_fixture_session(self.db, self.first, self.second, seed=24811, players=3)
        session.state.active_player = "C"
        item = StackItem("apnap-view", "S-view", "spell", "B", "Choose",
                         semantic_key="builtin:apnap", visibility=list("ABC"))
        session.state.stack.append(item)
        effect = {"op": "choose_cards_apnap", "players": ["B", "A", "C"], "count": 1}
        if hand:
            effect.update(zone="hand", then="discard")
            if flag:
                effect["hidden"] = True
        else:
            effect.update(zone="battlefield", then="sacrifice", filter={"type": "creature"})
            for seat in "ABC":
                if seat == skip:
                    continue
                session.engine.create_token(seat, name="Bear", quantity=2, characteristics={
                    "type_line": "Creature", "power": "2", "toughness": "2",
                })
        session.engine._issue_apnap_choice(
            effect=effect,
            continuation={"stack_ref": item.ref, "effects": [], "destination": None, "note": "test"},
        )
        session.initial_checkpoint = checkpoint_envelope(session.state)
        return session

    def choose(self, session, seat, ref, *, ok=True):
        before = authoritative_state_hash(session.state)
        result = session.act(f"pilot:{seat}", {"a": "choose", "cs": [ref]})
        self.assertEqual(ok, result.ok, result.summary)
        if not ok:
            self.assertEqual(before, authoritative_state_hash(session.state))

    def test_private_choices_bind_distinct_cards_and_replay(self):
        session = self.round_session(hand=True)
        chosen = []
        for seat in "CAB":
            principal = f"pilot:{seat}"
            self.assertEqual([principal], list(session.pending_principals()))
            ctx = session.packet(principal, full=True)["decision"]["ctx"]
            self.assertEqual({}, ctx["prior_public_choices"])
            self.assertNotIn("private_incarnations", ctx)
            for other in set("ABC") - {seat}:
                self.assertIsNone(session.packet(f"pilot:{other}", full=True)["decision"])
            for previous in chosen:
                self.assertNotIn(previous.ref, json.dumps(ctx))
                self.assertNotIn(previous.object_id, json.dumps(ctx))
                self.assertEqual("hand", session.state.cards[previous.object_id].zone)
            options = session.state.pending_decision.payload_by_actor[seat]["options"]
            card = session.engine._resolve_object(seat, options[-1], zones={"hand"})
            chosen.append(card)
            self.choose(session, seat, card.ref)
        for card in chosen:
            self.assertEqual("graveyard", session.state.cards[card.object_id].zone)
        assert_fixture_replays(self, session, self.db, "private-choices")

    def test_private_choice_rejects_alias_and_stale_incarnations(self):
        session = self.round_session(hand=True)
        first = session.state.pending_decision.payload_by_actor["C"]["options"][0]
        card = session.engine._resolve_object("C", first, zones={"hand"})
        self.choose(session, "C", card.object_id, ok=False)
        self.choose(session, "C", first)
        second = session.state.pending_decision.payload_by_actor["A"]["options"][0]
        current = session.engine._resolve_object("A", second, zones={"hand"})
        self.choose(session, "A", first, ok=False)
        for oid in (current.object_id, card.object_id):
            session.state.cards[oid].zone_change_counter += 1
            self.choose(session, "A", second, ok=False)
            session.state.cards[oid].zone_change_counter -= 1
        self.choose(session, "A", second)
        self.assertEqual(["pilot:B"], list(session.pending_principals()))

    def test_hand_zone_cannot_default_to_public(self):
        session = self.round_session(hand=True, flag=False)
        ref = session.state.pending_decision.payload_by_actor["C"]["options"][0]
        self.choose(session, "C", ref)
        ctx = session.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual({}, ctx["prior_public_choices"])
        self.assertNotIn(ref, json.dumps(ctx))

    def test_public_choices_follow_rotated_prefix(self):
        session = self.round_session(hand=False)
        prior = {}
        for seat in "CAB":
            ctx = session.packet(f"pilot:{seat}", full=True)["decision"]["ctx"]
            self.assertEqual(prior, ctx["prior_public_choices"])
            ref = session.state.pending_decision.payload_by_actor[seat]["options"][0]
            self.choose(session, seat, ref)
            prior[seat] = [ref]
        assert_fixture_replays(self, session, self.db, "public-choices")

    def test_no_option_seat_advances_once_without_an_extra_prompt(self):
        session = self.round_session(hand=False, skip="A")
        first = session.state.pending_decision.payload_by_actor["C"]["options"][0]
        self.choose(session, "C", first)
        self.assertEqual(["pilot:B"], list(session.pending_principals()))
        ctx = session.packet("pilot:B", full=True)["decision"]["ctx"]
        self.assertEqual({"C": [first], "A": []}, ctx["prior_public_choices"])
        last = session.state.pending_decision.payload_by_actor["B"]["options"][0]
        self.choose(session, "B", last)
        assert_fixture_replays(self, session, self.db, "automatic-prefix")

    def test_stale_private_prefix_cannot_switch_to_another_legal_card(self):
        session = self.round_session(hand=True)
        first, alternate = session.state.pending_decision.payload_by_actor["C"]["options"][:2]
        self.choose(session, "C", first)
        decision = session.state.pending_decision
        payload = decision.continuation["selection"]["payload"]
        payload["choice_state"]["selected"]["C"] = [alternate]
        self.choose(session, "A", decision.payload_by_actor["A"]["options"][0], ok=False)

    def test_mulligans_follow_chosen_starter_before_turn_one(self):
        session = CommanderSession.create(
            self.db, {"A": self.first, "B": self.second, "C": self.first},
            first_player="B", seed=24812, config=GameConfig(seed=24812, auto_pass_empty_priority=False),
        )
        for seat in "BCA":
            self.assertIsNone(session.state.active_player)
            self.assertEqual(["B", "C", "A"], session.engine.apnap_order())
            self.assertEqual("mulligan.declare", session.state.pending_decision.kind)
            self.assertEqual([f"pilot:{seat}"], list(session.pending_principals()))
            result = session.act(f"pilot:{seat}", {"a": "keep"})
            self.assertTrue(result.ok, result.summary)
