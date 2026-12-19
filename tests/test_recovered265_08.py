"""CR 702.143a-b and 702.170a-b. Exercise current staging and identity boundaries."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import advance_fixture_turn
import test_fixed_zone_cast_lifecycles as fixture
from quorune.cast_lifecycles import (
    FIXED_ZONE_CAST_DESIGNATION_FIELD,
    current_fixed_zone_cast_designation,
    fixed_zone_cast_designation,
)
from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.staged_cast_lifecycles import (
    build_staged_cast_offer,
    commit_staged_cast_lifecycle,
    reveal_foretold_cards,
)
from quorune.state_based_execution import commit_game_win


class StagingBoundaries(unittest.TestCase):
    _runtime = fixture.FixedZoneCastLifecycleRuntimeTests
    setUpClass = classmethod(_runtime.setUpClass.__func__)
    tearDownClass = classmethod(_runtime.tearDownClass.__func__)
    session = _runtime.session
    add_card = _runtime.add_card
    prepare_main = staticmethod(_runtime.prepare_main)
    action = staticmethod(_runtime.action)

    def _stage_foretell(self, session, seat, ref, *, register=True, name="Foretell Lifecycle Fixture"):
        engine = session.engine
        card = self.add_card(
            session, name=name, ref=ref, seat=seat, register=register,
        )
        engine.state.players[seat].mana_pool.update({"C": 4, "U": 2})
        self.prepare_main(session, seat=seat, active=seat)
        action = self.action(engine, card=card, action="stage_cast_lifecycle")
        result = session.act(f"pilot:{seat}", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(4, sum(engine.state.players[seat].mana_pool.values()))
        self.assertEqual([], engine.state.stack)
        self.assertEqual(seat, engine.state.priority_player)
        self.assertEqual(("exile", True, [seat]), (card.zone, card.face_down, card.known_to))
        self.assertFalse(any(
            row.get("card") == ref and row.get("action") == "cast"
            for row in engine._priority_action_hints(seat)["actions"]
        ))
        return card

    @staticmethod
    def _foretell_reveals(session):
        return [
            event for event in session.engine.state.events
            if event.code == "card.reveal"
            and event.details.get("reason") in {"foretell_owner_left", "foretell_game_end"}
        ]

    def test_foretell_denies_same_turn_then_accepts_only_owner_and_current_incarnation(self):
        session = self.session(70214369, players=4)
        engine = session.engine
        card = self._stage_foretell(session, "A", "FT-LATER")
        state = engine.state
        staged = card.annotations[FIXED_ZONE_CAST_DESIGNATION_FIELD]
        before = authoritative_state_hash(state)
        self.assertIsNone(fixed_zone_cast_designation(state, card, actor="A"))
        self.assertEqual(before, authoritative_state_hash(state))
        advance_fixture_turn(engine)
        self.prepare_main(session)
        current = fixed_zone_cast_designation(state, card, actor="A")
        self.assertIsNotNone(current)
        self.assertEqual(staged, current.to_dict())
        self.assertEqual("{1}{U}", current.lifecycle.cost_text)
        for opponent in "BCD":
            self.assertIsNone(fixed_zone_cast_designation(state, card, actor=opponent))
        for malformed in (
            {**staged, "logical_object_id": "stale"},
            {**staged, "created_turn_sequence": True},
            {**staged, "schema_version": 999},
            {**staged, "extra": "unknown"},
        ):
            with self.subTest(malformed=malformed):
                card.annotations[FIXED_ZONE_CAST_DESIGNATION_FIELD] = malformed
                self.assertIsNone(fixed_zone_cast_designation(state, card, actor="A"))
                view = session.packet("pilot:A", full=True)["state"]["players"]["A"]["ex"]
                self.assertFalse({"foretell_order", "foretell_cost", "foretold"}.intersection(view[0]))
        card.annotations[FIXED_ZONE_CAST_DESIGNATION_FIELD] = staged
        self.assertEqual(current, fixed_zone_cast_designation(state, card, actor="A"))

    def test_foretell_identity_expires_on_exit_even_if_the_same_card_is_exiled_again(self):
        session = self.session(70214366)
        engine = session.engine
        card = self._stage_foretell(session, "A", "FT-RETURN")
        original = current_fixed_zone_cast_designation(card)
        self.assertIsNotNone(original)
        engine.move_card(card.object_id, "hand", reason="Return to hand", log=False)
        self.assertIsNone(current_fixed_zone_cast_designation(card))
        engine.move_card(card.object_id, "exile", reason="Unrelated exile", log=False)
        self.assertNotEqual(original.logical_object_id, card.logical_object_id)
        self.assertIsNone(current_fixed_zone_cast_designation(card))
        live = self._stage_foretell(session, "A", "FT-LIVE", register=False)
        commit_game_win(engine, "A")
        # Exercise the snapshot explicitly. Automatic terminal dispatch is separate.
        reveal_foretold_cards(engine, departing=None)
        event, = self._foretell_reveals(session)
        self.assertEqual([live.object_id], event.changed_objects)

    def test_foretell_special_action_can_respond_on_own_turn_without_touching_the_stack(self):
        session = self.session(70214364)
        engine = session.engine
        card = self.add_card(session, name="Foretell Lifecycle Fixture", ref="FT-RESPONSE")
        engine.state.players["A"].mana_pool.update({"C": 2})
        self.prepare_main(session)
        item = StackItem(
            stack_id="response-test", ref="FT-STACK", kind="triggered_ability",
            controller="B", label="Stack timing control",
        )
        engine.state.stack.append(item)
        engine.state.phase, engine.state.step = "combat", "beginning_combat"
        engine.state.active_player = "B"
        self.assertIsNone(build_staged_cast_offer(engine, "A", card))
        engine.state.active_player = "A"
        offer = build_staged_cast_offer(engine, "A", card)
        self.assertIsNotNone(offer)
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        commit_staged_cast_lifecycle(engine, seat="A", response={**offer.to_dict(), "pay": "auto"})
        self.assertEqual([item], engine.state.stack)
        self.assertEqual("A", engine.state.priority_player)
        self.assertEqual("exile", card.zone)
        self.assertTrue(card.face_down)
        self.assertFalse(self._foretell_reveals(session))

    def test_plot_rechecks_authority_before_payment_and_replays_public_exile(self):
        session = self.session(70217002, players=4)
        engine = session.engine
        card = self.add_card(session, name="Plot Lifecycle Fixture", ref="PLOT-AUTH")
        engine.state.players["A"].mana_pool.update({"C": 2, "R": 1})
        self.prepare_main(session)
        offer = build_staged_cast_offer(engine, "A", card)
        self.assertIsNotNone(offer)
        response = {**offer.to_dict(), "pay": "auto"}
        self.assertIsNone(build_staged_cast_offer(engine, "B", card))
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(card.ref, json.dumps(session.packet(principal, full=True)))
        for overrides in (
            {"proposal_fingerprint": "f" * 64},
            {"ability": "another"},
            {"lifecycle": {}},
        ):
            with self.subTest(overrides=overrides):
                before = authoritative_state_hash(engine.state)
                with patch.object(engine, "_pay_for_cost") as pay:
                    with self.assertRaises(GameRuleError):
                        commit_staged_cast_lifecycle(
                            engine, seat="A", response={**response, **overrides},
                        )
                    pay.assert_not_called()
                self.assertEqual(before, authoritative_state_hash(engine.state))

        self.prepare_main(session, seat="B")
        before = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(GameRuleError, "priority"):
            commit_staged_cast_lifecycle(engine, seat="A", response=response)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.prepare_main(session)
        stage = self.action(engine, card=card, action="stage_cast_lifecycle")
        prior = card.logical_object_id
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        result = session.act("pilot:A", {"action_id": stage["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertFalse(engine.state.stack)
        self.assertNotEqual(prior, card.logical_object_id)
        self.assertEqual("exile", card.zone)
        self.assertEqual(set(engine.seats), set(card.known_to))
        self.assertEqual(0, sum(engine.state.players["A"].mana_pool.values()))
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "plot-replay"
            session.save(path)
            replay = replay_record(path, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(authoritative_state_hash(engine.state), replay["final_state_hash"])
