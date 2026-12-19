from __future__ import annotations
import unittest
import common
import test_bloodthirst_rules as fixtures
from quorune.record import authoritative_state_hash
from quorune.semantic_runtime.zone_replacements import capture_zone_change_replacement_snapshot, prepare_zone_change_replacement_snapshot


class BloodthirstRuntimeTests(unittest.TestCase):
    setUpClass = fixtures.BloodthirstRuntimeTests.__dict__["setUpClass"]
    tearDownClass = fixtures.BloodthirstRuntimeTests.__dict__["tearDownClass"]
    session = fixtures.BloodthirstRuntimeTests.__dict__["session"]
    add_card = fixtures.BloodthirstRuntimeTests.__dict__["add_card"]
    register_bloodthirst = fixtures.BloodthirstRuntimeTests.__dict__["register_bloodthirst"]

    def test_damage_recipient_is_compared_to_destination_controller_not_owner(self):
        from quorune.turn_history import opponent_damage_total_this_turn

        session = self.session(70254110, players=4)
        engine = session.engine
        card = self.add_card(
            engine, seat="A", controller="C", name="Bloodscale Prowler", ref="recipient-check"
        )
        self.register_bloodthirst(engine, card)
        for amount in (2, 5):
            engine._record_turn_history(
                "player_damaged", actor="B", target="A", target_kind="player", amount=amount
            )
        before = authoritative_state_hash(engine.state)
        for controller, total, expected in (("A", 0, []), ("C", 7, [1])):
            with self.subTest(controller=controller):
                self.assertEqual(
                    opponent_damage_total_this_turn(
                        engine.state.turn_history, turn_sequence=engine.state.turn_sequence,
                        player=controller, active_players=engine.seats,
                    ),
                    total,
                )
                snapshot = capture_zone_change_replacement_snapshot(
                    engine,
                    ((card.object_id, "battlefield"),),
                    destination_controllers={card.object_id: controller},
                )
                subject, = snapshot.subjects
                self.assertEqual(subject.destination_controller, controller)
                self.assertIs(subject.opponent_was_dealt_damage_this_turn, bool(total))
                prepared = prepare_zone_change_replacement_snapshot(snapshot)[card.object_id]
                self.assertEqual(
                    [event.payload["amount"] for event in prepared.counter_events],
                    expected,
                )
                self.assertEqual(before, authoritative_state_hash(engine.state))
