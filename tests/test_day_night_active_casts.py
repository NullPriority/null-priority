"""Check CR 732.2a–b against completed journals and the live untap owner."""

from copy import deepcopy
from itertools import permutations
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import test_spell_history_transformations as history_fixtures
from quorune.day_night import apply_untap_day_night_transition, _designation_after_casts
from quorune.day_night_model import DayNightError
from quorune.model import TurnHistory, TurnHistoryEvent
from quorune.turn_history import previous_turn_spell_cast_counts, roll_turn_history


class PriorActiveCastTests(unittest.TestCase):
    @staticmethod
    def completed(*actors):
        history = TurnHistory(
            turn_sequence=7,
            events=[TurnHistoryEvent(kind="spell_cast", actor=actor) for actor in actors],
        )
        rolled = roll_turn_history(history, next_turn_sequence=8, previous_active_player="B")
        return TurnHistory.from_dict(rolled.to_dict())

    @staticmethod
    def host(designation, history):
        return SimpleNamespace(
            state=SimpleNamespace(
                turn_sequence=8, day_night=designation, turn_history=history, cards={},
            ),
            active_seats=("A", "B", "C", "D"),
            semantics=SimpleNamespace(programs_for_event=lambda event: ()),
            _log=Mock(),
        )

    def test_shared_turn_uses_each_active_seat_without_pooling(self):
        vectors = (
            ((), "night", "night"),
            (("A", "D", "A"), "night", "night"),
            (("C",), "day", "night"),
            (("B", "C", "D", "D"), "day", "night"),
            (("C", "C"), "day", "day"),
            (("B", "B", "B", "C"), "day", "day"),
        )
        for actors, after_day, after_night in vectors:
            journal = self.completed(*actors)
            counts = previous_turn_spell_cast_counts(journal, current_turn_sequence=8)
            original = dict(counts)
            for team in permutations(("B", "C")):
                for current, expected in (("day", after_day), ("night", after_night)):
                    with self.subTest(team=team, actors=actors, current=current):
                        self.assertEqual(expected, _designation_after_casts(
                            current, previous_active_player="B", previous_active_players=team, cast_counts=counts,
                        ))
                        self.assertEqual(original, counts)

    def test_untap_uses_only_prior_actor_and_never_current_turn_or_opponents(self):
        for prior, actors, expected in (
            ("day", ("C", "C"), "night"),
            ("day", ("B",), "day"),
            ("night", ("C", "C", "B"), "night"),
            ("night", ("D", "B", "B"), "day"),
        ):
            with self.subTest(prior=prior, actors=actors):
                history = self.completed(*actors)
                history.events.extend(TurnHistoryEvent(kind="spell_cast", actor="B") for _ in range(2))
                before = deepcopy(history.to_dict())
                host = self.host(prior, history)
                held = []
                self.assertEqual((expected, ()), apply_untap_day_night_transition(host, trigger_batch=held))
                self.assertEqual(expected, host.state.day_night)
                self.assertEqual(before, history.to_dict())
                self.assertEqual([], held)
                if expected == prior:
                    host._log.assert_not_called()
                else:
                    host._log.assert_called_once()
                    event = host._log.call_args
                    self.assertEqual((None, "game.day_night"), event.args[:2])
                    self.assertEqual(
                        {"from": prior, "to": expected, "reason": "previous active player's spell count at untap"},
                        event.args[3],
                    )
                    self.assertEqual(list(host.active_seats), event.kwargs["changed_players"])

    def test_unavailable_history_is_distinct_from_an_empty_turn(self):
        for history in (None, TurnHistory(turn_sequence=8), TurnHistory(turn_sequence=9)):
            host = self.host("day", history)
            self.assertEqual(("day", ()), apply_untap_day_night_transition(host, trigger_batch=[]))
            host._log.assert_not_called()
        host = self.host("day", self.completed())
        self.assertEqual(("night", ()), apply_untap_day_night_transition(host, trigger_batch=[]))
        host._log.assert_called_once()

    def test_invalid_active_groups_and_counts_cannot_publish_a_transition(self):
        for seats in ((), ("",), ("B", "B"), ("B", None), "B"):
            with self.subTest(seats=seats), self.assertRaises(DayNightError):
                _designation_after_casts("day", previous_active_player="B", previous_active_players=seats, cast_counts={})
        for counts in ({"B": True}, {"B": -1}, {"C": 2.0}, {"": 1}):
            host = self.host("night", self.completed("B", "B"))
            host.state.turn_history.previous_spell_cast_counts.update(counts)
            before = deepcopy(host.state.turn_history.previous_spell_cast_counts)
            with self.subTest(counts=counts), self.assertRaises(DayNightError):
                apply_untap_day_night_transition(host, trigger_batch=[])
            self.assertEqual("night", host.state.day_night)
            self.assertEqual(before, host.state.turn_history.previous_spell_cast_counts)
            host._log.assert_not_called()

    def test_invalid_journal_is_not_a_spell_free_turn(self):
        valid = self.completed("B", "B")
        for field, value in (("schema_version", 2), ("turn_sequence", 7), ("previous_turn_sequence", 5),
                             ("previous_active_player", None)):
            with self.subTest(field=field):
                history = deepcopy(valid)
                setattr(history, field, value)
                for initial in ("day", "night"):
                    host = self.host(initial, history)
                    self.assertEqual((initial, ()), apply_untap_day_night_transition(host, trigger_batch=[]))
                    host._log.assert_not_called()


class ActiveTurnIntegrationTests(unittest.TestCase):
    setUpClass = classmethod(history_fixtures.SpellHistoryTransformationTests.setUpClass.__func__)
    tearDownClass = classmethod(history_fixtures.SpellHistoryTransformationTests.tearDownClass.__func__)
    session = history_fixtures.SpellHistoryTransformationTests.session
    prepare_completed_turn = staticmethod(history_fixtures.SpellHistoryTransformationTests.prepare_completed_turn)
    begin_next_turn = staticmethod(history_fixtures.SpellHistoryTransformationTests.begin_next_turn)

    def test_extra_turn_and_rotated_active_seat_consume_exactly_one_journal(self):
        s = self.session(732218)
        s.state.day_night = "day"
        # An extra turn retains B as active. D's two spells must not
        # override B's zero, and a later quiet turn cannot reuse D's pair.
        for sequence, previous, upcoming, actors, expected in (
            (20, "B", "B", ("D", "D"), "night"),
            (21, "B", "C", ("B", "A", "A"), "night"),
            (22, "C", "D", ("C", "C"), "day"),
            (23, "D", "A", (), "night"),
        ):
            with self.subTest(sequence=sequence):
                self.prepare_completed_turn(s, sequence=sequence, active=previous, spell_actors=actors)
                events_before = len(s.state.events)
                old = s.state.day_night
                self.begin_next_turn(s, upcoming)
                history = s.state.turn_history
                self.assertEqual(previous, history.previous_active_player)
                self.assertEqual(sequence, history.previous_turn_sequence)
                self.assertEqual(upcoming, s.state.active_player)
                self.assertEqual(expected, s.state.day_night)
                changed = [event for event in s.state.events[events_before:] if event.code == "game.day_night"]
                self.assertEqual(int(old != expected), len(changed))
                self.assertEqual(
                    {name: actors.count(name) for name in set(actors)},
                    TurnHistory.from_dict(history.to_dict()).previous_spell_cast_counts,
                )
