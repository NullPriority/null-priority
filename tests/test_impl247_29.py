"""CR 702.97a through activation, authoritative movement, and resolution."""
import json
import tempfile
import unittest
from pathlib import Path

from tests import test_fixed_counter_keyword_activations as fixtures
from quorune.counter_keyword_abilities import (
    CounterKeywordAbilityError, record_scavenge_payment, scavenge_power,
)
from quorune.errors import StateInvariantError
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.zone_transitions import ZoneTransitionOwner
from engine_advance_support import reset_session_checkpoint_and_logs


class ScavengePaymentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base = fixtures.FixedCounterKeywordRuntimeTests
        base.setUpClass()
        cls.addClassCleanup(base.tearDownClass)
        cls.fixture = base()

    def test_departure_and_return_do_not_rebind(self):
        session, source, target = self.fixture._activate_scavenge(7029729, compiled=True)
        engine = session.engine
        item = engine.state.stack[-1]
        paid = source.logical_object_id
        self.assertEqual(paid, item.context["scavenge_paid_exile_v1"])
        source.annotations["continuous_power"] = 7
        engine.move_card(source.object_id, "hand", log=False)
        self.assertEqual({"identity": paid, "power": 7},
                         item.context["scavenge_exile_power_v1"])
        projector = StateProjector(self.fixture.db, engine.state)
        for seat in engine.seats:
            principal = f"pilot:{seat}"
            row = projector._stack_snapshot(principal)[0]
            self.assertEqual([target.ref], row["targets"])
            self.assertNotIn("scavenge_paid_exile_v1", json.dumps(row))
            self.assertNotIn("scavenge_exile_power_v1", json.dumps(row))
            self.assertNotIn(paid, json.dumps(row))
        engine.move_card(source.object_id, "exile", log=False)
        self.assertNotEqual(paid, source.logical_object_id)
        source.annotations["continuous_power"] = 12
        engine.move_card(source.object_id, "graveyard", log=False)
        self.fixture.pass_until(session, lambda: not engine.state.stack)
        self.assertEqual(7, target.counters.get("+1/+1", 0))

    def test_batch_captures_only_paid_exile(self):
        session, source, target = self.fixture._activate_scavenge(7029730)
        engine = session.engine
        other = self.fixture.add_card(
            session, seat="B", name="Deadbridge Goliath", ref="B-other-exile",
            zone="exile", register=False,
        )
        other.annotations["continuous_power"] = 18
        source.annotations["continuous_power"] = 4
        ZoneTransitionOwner(engine).move_cards_simultaneously(
            ((other.object_id, "graveyard"), (source.object_id, "hand")),
            reason="Scavenge simultaneous departure",
        )
        self.assertEqual(4, scavenge_power(engine, engine.state.stack[-1]))
        self.fixture.pass_until(session, lambda: not engine.state.stack)
        self.assertEqual(4, target.counters.get("+1/+1", 0))

    def test_duplicate_payment_fails_without_mutation(self):
        session, source, _ = self.fixture._activate_scavenge(7029731)
        engine = session.engine
        before = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(StateInvariantError, "Duplicate Scavenge"):
            record_scavenge_payment(engine, source, error_type=StateInvariantError)
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_missing_or_forged_payment_cannot_use_live_card(self):
        session, source, _ = self.fixture._activate_scavenge(7029732)
        engine = session.engine
        item = engine.state.stack[-1]
        self.assertEqual(5, scavenge_power(engine, item))
        for forged in (None, True, item.context["source_logical_object_id"], "B@1"):
            with self.subTest(payment=forged):
                item.context["scavenge_paid_exile_v1"] = forged
                with self.assertRaises(CounterKeywordAbilityError):
                    scavenge_power(engine, item)
        item.context["scavenge_paid_exile_v1"] = source.logical_object_id
        item.context["scavenge_exile_power_v1"] = {
            "identity": source.logical_object_id, "power": 45,
        }
        with self.assertRaisesRegex(CounterKeywordAbilityError, "Premature"):
            scavenge_power(engine, item)

    def test_unrepresented_departure_fails_before_move(self):
        session, source, _ = self.fixture._activate_scavenge(7029733)
        engine = session.engine
        source.annotations["continuous_power"] = "*"
        before = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(StateInvariantError, "Scavenge power"):
            engine.move_card(source.object_id, "hand", log=False)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual("exile", source.zone)

    def test_departed_source_replays_from_four_player_checkpoint(self):
        session, source, target = self.fixture._activate_scavenge(7029734)
        engine = session.engine
        source.annotations["continuous_power"] = 9
        engine.move_card(source.object_id, "graveyard", log=False)
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
        self.fixture.pass_until(session, lambda: not engine.state.stack)
        self.assertEqual(9, target.counters.get("+1/+1", 0))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scavenge-departure"
            session.save(path)
            replay = replay_record(path, self.fixture.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(authoritative_state_hash(engine.state), replay["final_state_hash"])

    def test_inconsistent_origin_cannot_reassign_receipt(self):
        session, source, _ = self.fixture._activate_scavenge(7029735)
        engine = session.engine
        item = engine.state.stack[-1]
        expected = item.context["scavenge_paid_exile_v1"]
        for forged in ("B@0", source.logical_object_id, "no-serial", True):
            with self.subTest(origin=forged):
                item.context["source_logical_object_id"] = forged
                with self.assertRaises(CounterKeywordAbilityError):
                    scavenge_power(engine, item)
                self.assertEqual(expected, item.context["scavenge_paid_exile_v1"])

    def test_receipt_requires_original_semantic_program(self):
        from quorune.counter_keyword_abilities import bind_scavenge_amount

        session, _, _ = self.fixture._activate_scavenge(7029736)
        engine = session.engine
        item = engine.state.stack[-1]
        effect = engine.semantics.get(item.semantic_key).effects[0]
        item.semantic_key = "missing:scavenge"
        with self.assertRaisesRegex(CounterKeywordAbilityError, "activated program"):
            bind_scavenge_amount(engine, item, effect)

    def test_altered_recipient_never_bypasses_binding(self):
        from quorune.semantic_runtime.context import SemanticNodeError
        from quorune.semantic_runtime.values import resolve_semantic_value

        session, _, _ = self.fixture._activate_scavenge(7029737)
        engine = session.engine
        item = engine.state.stack[-1]
        effect = engine.semantics.get(item.semantic_key).effects[0]
        for mutation in ({"card": "$source"}, {"amount": True}, {"counter": "level"}):
            with self.subTest(mutation=mutation):
                with self.assertRaisesRegex(SemanticNodeError, "Scavenge placement"):
                    resolve_semantic_value(engine, {**effect, **mutation}, item)
