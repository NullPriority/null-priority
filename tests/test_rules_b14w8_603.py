"""Behavioral witnesses (Worker B14-w8) for partially implemented CR 603 rules.

Covers currently implemented slices while leaving full rule promotion blocked
pending out-of-scope compiler/engine work:
- CR 603.6: Zone-change occurrence incarnation advancement, leave-and-return
  identity mismatch, and hidden-zone projection isolation.
- CR 603.6c: Leaves-the-battlefield triggers (`permanent.leave`, `creature.dies`,
  `permanent.graveyard`) capture pre-move controller/zone; non-battlefield
  departures never emit leaves-the-battlefield events.
- CR 603.10a: Look-back-in-time (`source_timing="before"`) for LTB, sacrifice,
  and graveyard-departure events vs post-event (`source_timing="after"`) for
  entry and graveyard-arrival events, plus live `CommanderEngine` simultaneous
  departure observation and replay determinism.
"""

from __future__ import annotations

import json
import unittest

from common import find_fixture_card, keep_all, load_assets, make_session
from quorune.semantics import SemanticProgram
from quorune.zone_trigger_events import ZoneTransitionKind, normalized_zone_trigger_events
from tests.test_zone_trigger_events import occurrence
from native_database_fixture import native_database_teardown
from card_setup_support import make_default_test_session


class B14w8ZoneTriggerModelTests(unittest.TestCase):
    """Pure contract checks for CR 603.6 / 603.6c / 603.10a event normalization."""

    def test_603_10a_ltb_sacrifice_and_graveyard_departure_use_before_timing(self) -> None:
        # Leaves-the-battlefield (battlefield -> exile)
        ltb = occurrence(
            origin="battlefield",
            destination="exile",
            previous_controller="B",
            current_controller="A",
        )
        ltb_events = {e.kind: e for e in normalized_zone_trigger_events(ltb)}
        self.assertIn("permanent.leave", ltb_events)
        self.assertEqual("before", ltb_events["permanent.leave"].source_timing)
        self.assertEqual("B", ltb_events["permanent.leave"].context["controller"])
        self.assertEqual("B", ltb_events["permanent.leave"].context["previous_controller"])
        self.assertEqual("object-1:0", ltb_events["permanent.leave"].context["card_object_identity"])

        # Sacrifice (battlefield -> graveyard with SACRIFICE transition kind)
        sac = occurrence(
            origin="battlefield",
            destination="graveyard",
            previous_controller="B",
            current_controller="A",
            transition_kind=ZoneTransitionKind.SACRIFICE,
        )
        sac_events = {e.kind: e for e in normalized_zone_trigger_events(sac)}
        self.assertIn("permanent.sacrificed", sac_events)
        self.assertEqual("before", sac_events["permanent.sacrificed"].source_timing)
        self.assertEqual("B", sac_events["permanent.sacrificed"].context["controller"])
        self.assertEqual("object-1:0", sac_events["permanent.sacrificed"].context["card_object_identity"])

        # Card leaves graveyard (graveyard -> exile)
        gy_leave = occurrence(
            origin="graveyard",
            destination="exile",
            previous_controller="A",
            current_controller="A",
        )
        gy_events = {e.kind: e for e in normalized_zone_trigger_events(gy_leave)}
        self.assertIn("card.leave_graveyard", gy_events)
        self.assertEqual("before", gy_events["card.leave_graveyard"].source_timing)
        self.assertEqual("object-1:0", gy_events["card.leave_graveyard"].context["card_object_identity"])

    def test_603_6c_non_battlefield_departure_never_emits_ltb(self) -> None:
        from_hand = occurrence(origin="hand", destination="graveyard")
        kinds_hand = {e.kind for e in normalized_zone_trigger_events(from_hand)}
        self.assertNotIn("permanent.leave", kinds_hand)
        self.assertNotIn("creature.dies", kinds_hand)
        self.assertNotIn("permanent.graveyard", kinds_hand)
        self.assertIn("card.enter_graveyard", kinds_hand)

        from_library = occurrence(origin="library", destination="graveyard")
        kinds_lib = {e.kind for e in normalized_zone_trigger_events(from_library)}
        self.assertNotIn("permanent.leave", kinds_lib)
        self.assertNotIn("permanent.graveyard", kinds_lib)
        self.assertIn("card.enter_graveyard", kinds_lib)

    def test_603_10a_negative_entry_and_graveyard_arrival_use_after_timing(self) -> None:
        entry = occurrence(origin="hand", destination="battlefield")
        entry_events = {e.kind: e for e in normalized_zone_trigger_events(entry)}
        self.assertIn("permanent.enter", entry_events)
        self.assertEqual("after", entry_events["permanent.enter"].source_timing)
        self.assertEqual("object-1:1", entry_events["permanent.enter"].context["card_object_identity"])

        gy_enter = occurrence(origin="library", destination="graveyard")
        gy_enter_events = {e.kind: e for e in normalized_zone_trigger_events(gy_enter)}
        self.assertIn("card.enter_graveyard", gy_enter_events)
        self.assertEqual("after", gy_enter_events["card.enter_graveyard"].source_timing)
        self.assertEqual("object-1:1", gy_enter_events["card.enter_graveyard"].context["card_object_identity"])


class B14w8LiveZoneTriggerTests(unittest.TestCase):
    """Live `CommanderEngine` witnesses for CR 603.6, 603.6c, and 603.10a."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def make_engine(self, seed: int):
        session = make_default_test_session(
            self,
            make_session_fn=make_session,
            players=2,
            seed=seed,
            keep_all_fn=keep_all,
        )
        engine = session.engine
        engine.state.priority_player = "A"
        engine.state.stack.clear()
        return session, engine

    def _register(self, engine, card, *, suffix: str, active_zone: str, event: str):
        key = f"{card.oracle_id}:b14w8:{suffix}"
        engine.semantics.put(
            SemanticProgram(
                key=key,
                label=key,
                oracle_id=card.oracle_id,
                ability_id=f"b14w8:{suffix}",
                active_zone=active_zone,
                event=event,
                effects=[],
            )
        )
        return key

    def _queued_triggers(self, engine, label: str):
        return [
            item
            for batch in engine.state.pending_trigger_batches
            for item in batch.items
            if item.label == label
        ]

    def test_603_6_incarnation_changes_on_leave_and_return(self) -> None:
        _session, engine = self.make_engine(6030601)
        card = find_fixture_card(engine, "A", "Sol Ring")
        engine.move_card(card.object_id, "battlefield", controller="A", log=False)
        original_id = card.logical_object_id

        engine.move_card(card.object_id, "exile", controller="A", log=False)
        exiled_id = card.logical_object_id
        self.assertNotEqual(original_id, exiled_id)

        engine.move_card(card.object_id, "battlefield", controller="A", log=False)
        returned_id = card.logical_object_id
        self.assertNotEqual(original_id, returned_id)
        self.assertNotEqual(exiled_id, returned_id)

    def test_603_6_hidden_zone_move_does_not_leak_card_ref_to_opponent(self) -> None:
        session, engine = self.make_engine(6030602)
        card = find_fixture_card(engine, "A", "Sol Ring")
        engine.move_card(card.object_id, "library", controller="A", log=False)
        opponent_packet = json.dumps(session.packet("pilot:B", full=True))
        self.assertNotIn(card.ref, opponent_packet)

    def test_603_10a_simultaneous_ltb_lookback_and_replay_determinism(self) -> None:
        def run():
            _session, engine = self.make_engine(6031001)
            watcher = find_fixture_card(engine, "A", "Sol Ring")
            victim = find_fixture_card(engine, "A", "Sensei's Divining Top")
            engine.move_card(watcher.object_id, "battlefield", controller="A", log=False)
            engine.move_card(victim.object_id, "battlefield", controller="B", log=False)
            label = self._register(
                engine,
                watcher,
                suffix="ltb-watch",
                active_zone="battlefield",
                event="permanent.leave",
            )
            victim_lki = victim.logical_object_id
            engine._move_cards_simultaneously(
                ((watcher.object_id, "graveyard"), (victim.object_id, "graveyard")),
                reason="b14w8 simultaneous departure",
            )
            items = self._queued_triggers(engine, label)
            observed = [
                (
                    item["context"]["card"],
                    item["context"]["card_object_identity"].split("@", 1)[1],
                    item["context"]["controller"],
                    item["context"]["previous_controller"],
                )
                for item in items
            ]
            # Both watcher and victim left simultaneously, so watcher sees both.
            self.assertEqual(2, len(observed))
            self.assertIn(
                (victim.ref, victim_lki.split("@", 1)[1], "B", "B"),
                observed,
            )
            return observed

        first = run()
        second = run()
        self.assertEqual(first, second)

    def test_603_6c_graveyard_departure_does_not_trigger_ltb_observer(self) -> None:
        _session, engine = self.make_engine(6030631)
        watcher = find_fixture_card(engine, "A", "Sol Ring")
        card = find_fixture_card(engine, "A", "Sensei's Divining Top")
        engine.move_card(watcher.object_id, "battlefield", controller="A", log=False)
        engine.move_card(card.object_id, "graveyard", controller="A", log=False)
        ltb_label = self._register(
            engine,
            watcher,
            suffix="ltb-only",
            active_zone="battlefield",
            event="permanent.leave",
        )
        engine._move_cards_simultaneously(
            ((card.object_id, "exile"),),
            reason="b14w8 graveyard departure",
        )
        self.assertEqual([], self._queued_triggers(engine, ltb_label))

        # Positive control: moving the same card from the battlefield to exile
        # DOES fire the leaves-the-battlefield observer.
        engine.move_card(card.object_id, "battlefield", controller="A", log=False)
        engine._move_cards_simultaneously(
            ((card.object_id, "exile"),),
            reason="b14w8 battlefield departure",
        )
        self.assertEqual(1, len(self._queued_triggers(engine, ltb_label)))


if __name__ == "__main__":
    unittest.main()
