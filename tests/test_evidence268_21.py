"""Runtime evidence for echo reacquisition and independent modular transfers."""

import tempfile
import unittest
from pathlib import Path

import test_echo_rules as echo
import test_modular_rules as modular
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from engine_advance_support import reset_session_checkpoint_and_logs


class ModularIndependenceTests(unittest.TestCase):
    def test_each_transfer_uses_full_departure_count_and_its_own_decision(self):
        class Fixture(modular.ModularRuntimeTests):
            pass

        Fixture.setUpClass()
        self.addCleanup(Fixture.tearDownClass)
        fixture = Fixture()
        for first, second in ((False, True), (True, False), (True, True), (False, False)):
            with self.subTest(first=first, second=second):
                session = fixture.session(2684321, players=4)
                engine = session.engine
                fixture.register_modular(engine, name="Modular Twin Fixture", expected_instances=2)
                target = fixture.add_card(
                    engine, seat="B", name="Brudiclad, Telchor Engineer", ref="twin-recipient",
                )
                source = fixture.add_card(
                    engine, seat="A", name="Modular Twin Fixture", ref="twins", zone="graveyard",
                )
                fixture.move_with_replacement_order(
                    engine, source.object_id, "battlefield", controller="A", log=False,
                )
                self.assertEqual(3, source.counters["+1/+1"])
                engine.move_card(source.object_id, "graveyard", log=False, semantic_events=True)
                engine._stabilize()
                self.assertEqual(["pilot:A"], session.pending_principals())
                self.assertEqual("trigger.order", session.state.pending_decision.kind)
                reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)

                total = 0
                for accepted in (first, second):
                    result = fixture._act_pending(session, target_ref=target.ref, accept=accepted)
                    self.assertTrue(result.ok, result.summary)
                    if accepted:
                        total += 3
                    recipient = session.state.cards[target.object_id]
                    self.assertEqual(total, recipient.counters.get("+1/+1", 0))
                self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
                expected = authoritative_state_hash(session.state)
                with tempfile.TemporaryDirectory() as directory:
                    record = Path(directory) / "twin-transfers"
                    session.save(record)
                    replay = replay_record(record, fixture.db, verify=True)
                self.assertTrue(replay["ok"], replay)
                self.assertEqual(expected, replay["final_state_hash"])


class EchoReacquisitionTests(unittest.TestCase):
    def test_returning_control_before_next_upkeep_reopens_echo(self):
        class Fixture(echo.EchoRuntimeTests):
            pass

        Fixture.setUpClass()
        self.addCleanup(Fixture.tearDownClass)
        fixture = Fixture()
        for returned in (False, True):
            with self.subTest(returned=returned):
                session = fixture.session(2683021)
                engine = session.engine
                source = fixture.add_echo_permanent(engine, ref="echo-round-trip")
                fixture.echo_program(engine, source)
                self.assertEqual(1, len(fixture.discover_upkeep(engine, "A")))
                previous = engine.state.players["A"].last_upkeep_timestamp
                incarnation = source.logical_object_id
                if returned:
                    engine.change_control(source.object_id, "B", reason="Temporary control")
                    engine.change_control(source.object_id, "A", reason="Control returns")
                    self.assertGreater(source.acquired_control_timestamp, previous)
                self.assertEqual([], fixture.discover_upkeep(engine, "B"))
                self.assertEqual(previous, engine.state.players["A"].last_upkeep_timestamp)
                self.assertEqual(incarnation, source.logical_object_id)
                items = fixture.discover_upkeep(engine, "A")
                if not returned:
                    self.assertEqual([], items)
                    continue
                self.assertEqual(1, len(items))
                self.assertEqual(source.acquired_control_timestamp,
                                 items[0].context["echo_control_acquisition_timestamp"])
                engine.state.players["A"].mana_pool.update({"W": 2, "C": 3})
                fixture.begin_echo_resolution(engine, items[0])
                self.assertEqual(["A"], engine.state.pending_decision.actors)
                result = session.act("pilot:A", {
                    "action_id": "choose", "pay": False, "plan": "DECLINE_ECHO",
                    "reason": "Decline after regaining control.",
                })
                self.assertTrue(result.ok, result.summary)
                self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
