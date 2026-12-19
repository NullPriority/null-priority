"""CR 701.56a and 702.62b, host resolution without adding a card permission."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from inherited_composition_fixture import InheritedNativeFixture
from quorune.counter_placement import CounterPlacementError
from quorune.engine import CommanderEngine
from quorune.record import authoritative_state_hash
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.time_travel import TimeTravelChoice
from quorune.suspend import SUSPEND_CAST_SEMANTIC_KEY, record_cast_suspension
from quorune.trigger_processing import begin_pending_trigger_batch


class TimeTravelTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "time-travel.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/suspend-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Time travel", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def scene(self):
        host = self.session(7015601).engine
        for ref, seat, zone, count in (
            ("clock", "A", "battlefield", 2),
            ("zero", "A", "battlefield", 0),
            ("opponent", "B", "battlefield", 1),
            ("future", "A", "exile", 2),
            ("other", "C", "exile", 1),
            ("ordinary", "A", "exile", 1),
            ("empty", "A", "exile", 0),
        ):
            card = self.add(host, "Grizzly Bears", ref=ref, seat=seat, zone=zone)
            card.known_to = list(host.seats)
            card.revealed_to = list(host.seats)
            if count:
                card.counters["time"] = count
            if zone == "exile" and ref != "ordinary":
                record_cast_suspension(host, card)
        return host

    def choice(self, host):
        return TimeTravelChoice.prepare(
            host, "A", {"op": "time_travel", "player": "A"}, source_ref=None,
        )

    def counts(self, host):
        return tuple(host.state.cards["fixture:" + ref].counters.get("time", 0)
                     for ref in ("clock", "future"))

    def test_mixed_signs_private_offer_and_committed_replay(self):
        host = self.scene()
        before = authoritative_state_hash(host.state)
        choice = self.choice(host)
        offer = choice.request_for("A")
        schema = offer["legal_actions"][0]["choice_schema"]
        self.assertEqual(["clock", "future"], schema["legal_refs"])
        self.assertEqual(["add", "remove"], schema["legal_values"])
        self.assertEqual(0, schema["required"])
        for viewer in "BCD":
            self.assertIsNone(choice.request_for(viewer))
        self.assertNotIn("fixture:", str(offer))
        self.assertEqual(before, authoritative_state_hash(host.state))
        checkpoint = host.state.transaction_snapshot()
        choice.commit(host, "A", {"future": "remove", "clock": "add"})
        self.assertEqual((3, 1), self.counts(host))
        event = host.state.events[-1]
        self.assertEqual("keyword_action.time_travel.chosen", event.code)
        signs = dict(event.details["decisions"])
        self.assertEqual({"clock": "add", "future": "remove"}, signs)
        self.assertEqual(["clock", "future"], list(signs))
        replay = CommanderEngine(host.card_db, checkpoint, host.semantics)
        self.assertEqual(before, authoritative_state_hash(replay.state))
        self.choice(replay).commit(replay, "A", signs)
        self.assertEqual(authoritative_state_hash(host.state), authoritative_state_hash(replay.state))
        with self.assertRaises(SemanticChoiceError):
            choice.commit(host, "A", signs)
        self.assertEqual((3, 1), self.counts(host))

    def test_reverse_signs_empty_and_subset(self):
        host = self.scene()
        choice = self.choice(host)
        choice.commit(host, "A", {})
        self.assertEqual((2, 2), self.counts(host))
        with self.assertRaises(SemanticChoiceError):
            choice.commit(host, "A", {})
        self.choice(host).commit(host, "A", {"clock": "remove", "future": "add"})
        self.assertEqual((1, 3), self.counts(host))
        self.choice(host).commit(host, "A", {"clock": "remove"})
        self.assertEqual((0, 3), self.counts(host))
        self.assertEqual(["future"], [row.ref for row in self.choice(host).subjects])

    def test_illegal_map_and_wrong_player_are_atomic(self):
        host = self.scene()
        choice = self.choice(host)
        before = authoritative_state_hash(host.state)
        for ref in ("zero", "opponent", "other", "ordinary", "empty", "unknown"):
            with self.subTest(ref=ref), self.assertRaises(SemanticChoiceError):
                choice.commit(host, "A", {"clock": "add", ref: "remove"})
        for bad in (True, 1, "+1", "", None, ["add", "remove"]):
            with self.subTest(value=bad), self.assertRaises(SemanticChoiceError):
                choice.commit(host, "A", {"clock": "add", "future": bad})
        with self.assertRaises(SemanticChoiceError):
            choice.commit(host, "C", {"clock": "remove"})
        with self.assertRaises(SemanticChoiceError):
            TimeTravelChoice.prepare(host, "A", {"op": "time_travel", "player": "B"}, source_ref=None)
        self.assertEqual(before, authoritative_state_hash(host.state))

    def test_control_and_ownership_use_different_seats(self):
        host = self.scene()
        host.state.cards["fixture:clock"].controller = "B"
        host.state.cards["fixture:future"].controller = "C"
        self.assertEqual(["future"], [row.ref for row in self.choice(host).subjects])
        other = TimeTravelChoice.prepare(
            host, "B", {"op": "time_travel", "player": "B"}, source_ref=None,
        )
        self.assertEqual(["clock", "opponent"], [row.ref for row in other.subjects])
        host.state.cards["fixture:future"].face_down = True
        self.assertIsNone(self.choice(host).request_for("A"))

    def test_stale_incarnation_count_or_control_rejects_whole_map(self):
        for field, value in (("zone_change_counter", 7), ("controller", "B"),
                             ("phased_out", True), ("counters", {"time": 5})):
            with self.subTest(field=field):
                host = self.scene()
                choice = self.choice(host)
                setattr(host.state.cards["fixture:clock"], field, value)
                before = authoritative_state_hash(host.state)
                with self.assertRaisesRegex(SemanticChoiceError, "Stale"):
                    choice.commit(host, "A", {"future": "remove", "clock": "add"})
                self.assertEqual(before, authoritative_state_hash(host.state))

    def test_suspension_does_not_follow_a_reentered_card(self):
        host = self.scene()
        choice = self.choice(host)
        future = host.state.cards["fixture:future"]
        future.zone_change_counter += 1
        before = authoritative_state_hash(host.state)
        with self.assertRaisesRegex(SemanticChoiceError, "Stale"):
            choice.commit(host, "A", {"clock": "add", "future": "remove"})
        self.assertEqual(["clock"], [row.ref for row in self.choice(host).subjects])
        self.assertEqual(before, authoritative_state_hash(host.state))

    def test_unused_replacement_choice_prevents_both_changes(self):
        host = self.scene()
        before = authoritative_state_hash(host.state)
        choice = self.choice(host)
        with self.assertRaisesRegex(CounterPlacementError, "without an applicable"):
            choice.commit(host, "A", {"clock": "add", "future": "remove"},
                          selections=("nonexistent",))
        self.assertEqual((2, 2), self.counts(host))
        self.assertEqual(before, authoritative_state_hash(host.state))
        choice.commit(host, "A", {"clock": "add", "future": "remove"})
        self.assertEqual((3, 1), self.counts(host))

    def test_rollback_after_both_counter_writes(self):
        host = self.scene()
        choice = self.choice(host)
        before = authoritative_state_hash(host.state)

        def fail_after_writes(*args, **kwargs):
            self.assertEqual((3, 1), self.counts(host))
            raise RuntimeError("publication failed")

        with patch("quorune.semantic_choices.time_travel.finish_counter_placement_commit",
                   side_effect=fail_after_writes):
            with self.assertRaisesRegex(RuntimeError, "publication failed"):
                choice.commit(host, "A", {"clock": "add", "future": "remove"})
        self.assertEqual((2, 2), self.counts(host))
        self.assertEqual(before, authoritative_state_hash(host.state))

    def test_printed_suspend_without_a_grant_triggers_once(self):
        host = self.scene()
        printed = self.add(host, "Suspend Creature Fixture", ref="printed", zone="exile")
        printed.known_to = list(host.seats)
        printed.revealed_to = list(host.seats)
        printed.counters["time"] = 1
        choice = self.choice(host)
        self.assertEqual(["clock", "future", "printed"], [row.ref for row in choice.subjects])
        choice.commit(host, "A", {"printed": "remove", "future": "add"})
        self.assertEqual((2, 3), self.counts(host))
        self.assertEqual(0, printed.counters.get("time", 0))
        self.assertFalse(begin_pending_trigger_batch(host))
        self.assertEqual([(SUSPEND_CAST_SEMANTIC_KEY, printed.object_id, "A")],
                         [(item.semantic_key, item.source_object_id, item.controller)
                          for item in host.state.stack])

    def test_last_counter_creates_one_suspend_trigger(self):
        host = self.scene()
        host.state.cards["fixture:future"].counters["time"] = 1
        self.choice(host).commit(host, "A", {"future": "remove"})
        self.assertEqual((2, 0), self.counts(host))
        self.assertFalse(begin_pending_trigger_batch(host))
        self.assertEqual([(SUSPEND_CAST_SEMANTIC_KEY, "fixture:future", "A")],
                         [(item.semantic_key, item.source_object_id, item.controller)
                          for item in host.state.stack])
        self.assertEqual(["clock"], [row.ref for row in self.choice(host).subjects])

    def test_apply_time_travel_dispatch_privacy_and_mutation_guards(self):
        import json

        from quorune.effect_runtime.damage_life_and_turns import _apply_time_travel
        from quorune.errors import GameRuleError

        host = self.scene()
        base = {
            "op": "time_travel",
            "player": "A",
            "revision": host.state.revision,
            "event_sequence": host.state.event_sequence,
            "decisions": {"clock": "add", "future": "remove"},
        }
        for bad in (
            {**base, "revision": host.state.revision + 1},
            {**base, "event_sequence": host.state.event_sequence + 1},
            {**base, "player": "B"},
            {**base, "extra": True},
        ):
            before = authoritative_state_hash(host.state)
            with self.subTest(bad=bad), self.assertRaises(GameRuleError):
                _apply_time_travel(host, bad, actor="A", operation="time_travel", reason="bad")
            self.assertEqual(before, authoritative_state_hash(host.state))

        checkpoint = host.state.transaction_snapshot()
        replay = CommanderEngine(host.card_db, checkpoint, host.semantics)
        for current in (host, replay):
            _apply_time_travel(current, base, actor="A", operation="time_travel", reason="dispatch")
            self.assertEqual((3, 1), self.counts(current))
            event = current.state.events[-1]
            self.assertEqual("keyword_action.time_travel.chosen", event.code)
            serialized = json.dumps(event.details)
            self.assertNotIn("fixture:", serialized)
            self.assertNotIn("logical_object_id", serialized)
        self.assertEqual(authoritative_state_hash(host.state), authoritative_state_hash(replay.state))

        from quorune.semantic_choices import time_travel as tt_mod
        host2 = self.scene()
        with patch.object(tt_mod.suspend, "suspended_card_spec", return_value=object()):
            refs = [row.ref for row in tt_mod._eligible(host2, "A")]
            with self.assertRaises(AssertionError):
                self.assertNotIn("ordinary", refs)
