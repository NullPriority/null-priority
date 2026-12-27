"""Check CR 732.2a–b against completed journals and the live untap owner."""

from copy import deepcopy
from dataclasses import replace
import json
from itertools import permutations
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import scenario_protocol_fixture as scenario
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import bound_native_database_setup
import test_spell_history_transformations as history_fixtures
from quorune.day_night import apply_untap_day_night_transition, _designation_after_casts
from quorune.day_night_model import DAY_TOGGLE_EVENT, DayNightError, day_night_toggle_runtime_dependencies
from quorune.haste import normalized_effective_keywords
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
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


class DayNightToggleTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = bound_native_database_setup(
        filename="day-night-results.sqlite3",
        sources=("bound-effect-program-cards.json", "initial-day-toggle-cards.json",
                 "attached-cast-restriction-cards.json", "activation-paid-creature-subtype-cards.json"),
        deck_name="Day and night",
    )

    OBSERVERS = (
        ("Sunrise Cavalier", {"C": 1, "R": 1, "W": 1}, {"trample", "haste"}),
        ("Firmament Sage", {"C": 3, "U": 1}, set()),
        ("Component Collector", {"C": 2, "U": 1}, set()),
        ("Brimstone Vandal", {"C": 2, "R": 1}, {"menace"}),
        ("Obsessive Astronomer", {"C": 1, "R": 1}, set()),
    )

    def test_entry_establishes_day_without_trigger_and_preserves_existing_night(self):
        for index, (name, mana, keywords) in enumerate(self.OBSERVERS):
            for initial in (None, "night"):
                with self.subTest(name=name, initial=initial):
                    game = self.session(732300 + index)
                    source = self.add(game.engine, name, zone="hand")
                    game.state.day_night = initial
                    scenario.prepare_checkpoint(self, game, source, mana=mana)
                    self.cast(game, "A", source)
                    self.resolve_top(game)
                    self.assertEqual(initial or "day", game.state.day_night)
                    self.assertEqual(0, self.trigger_count(game, source))
                    current = game.state.cards[source.object_id]
                    self.assertEqual("battlefield", current.zone)
                    self.assertLessEqual(keywords, normalized_effective_keywords(game.engine, current))
                    self.replay(game, load=True)

    def test_only_real_transitions_collect_each_present_observer_once(self):
        game = self.session(732360)
        observers = [self.add(game.engine, name) for name, _, _ in self.OBSERVERS]
        self.prepare(game)
        game.state.turn_sequence = 8
        expected = [card.object_id for card in observers]

        def collect(previous, actors, current, sources):
            game.state.day_night = previous
            game.state.turn_history = PriorActiveCastTests.completed(*actors)
            held = []
            apply_untap_day_night_transition(game.engine, trigger_batch=held)
            self.assertEqual(current, game.state.day_night)
            self.assertCountEqual(sources, [item.source_object_id for item in held], "toggle observers")

        for previous, actors, current in (
            (None, (), None), ("day", ("B",), "day"), ("night", ("B",), "night"),
            ("day", ("C", "C"), "night"), ("night", ("B", "B"), "day"),
        ):
            with self.subTest(previous=previous, actors=actors):
                collect(previous, actors, current, expected if current != previous else [])
        game.engine.move_card(expected[0], "graveyard", log=False, semantic_events=False)
        collect("day", (), "night", expected[1:])
        with patch("quorune.day_night._publish_day_night_toggle", return_value=None):
            with self.assertRaisesRegex(AssertionError, "toggle observers"):
                collect("day", (), "night", expected[1:])

    def test_toggle_requires_normalized_public_action_authority(self):
        record = self.db.lookup("Firmament Sage", fuzzy=False)
        self.assert_shared_capability_required(record.oracle_id, "trigger.event.normalized_public_action")

    def _begin(self, game, source):
        game.state.day_night = "day"
        scenario.prepare_checkpoint(self, game, source)
        self.until(game, lambda s: s.state.day_night == "night" and self.trigger_count(s, source))
        self.assertEqual(1, self.trigger_count(game, source))

    def _reject(self, game, seat, **payload):
        before = authoritative_state_hash(game.state)
        scenario.rejected_action(self, game.act, "pilot:" + seat, {"action_id": "choose", **payload})
        self.assertEqual(before, authoritative_state_hash(game.state))

    def _target(self, game, legal, illegal):
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        self._reject(game, "A", targets=[illegal.ref])
        self._reject(game, "C", targets=[legal.ref])
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "targets": [legal.ref]})

    def test_counter_requires_a_controlled_creature_and_rechecks_the_object(self):
        for bounce in (False, True):
            with self.subTest(bounce=bounce):
                game = self.session(732310 + bounce)
                source = self.add(game.engine, "Sunrise Cavalier")
                target = self.add(game.engine, "Grizzly Bears")
                rival = self.add(game.engine, "Generic Bound Body", seat="C")
                if bounce:
                    self.add(game.engine, "Island", seat="C")
                    spell = self.add(game.engine, "Unsummon", seat="C", zone="hand")
                self._begin(game, source)
                self._target(game, target, rival)
                if bounce:
                    self.cast_for(game, "C", spell, [target.ref])
                    self.resolve_top(game)
                self.assertIsNone(self.resolve(game))
                current = game.state.cards[target.object_id]
                self.assertEqual("hand" if bounce else "battlefield", current.zone)
                self.assertEqual(int(not bounce), current.counters.get("+1/+1", 0))
                self.assertNotIn("+1/+1", game.state.cards[source.object_id].counters)
                self.replay(game, load=True)

    def test_nonland_target_precedes_optional_resolution_choice(self):
        for index, (choice, tapped, result) in enumerate((
            ("tap", False, True), ("untap", True, False), ("decline", True, True),
        )):
            with self.subTest(choice=choice):
                game = self.session(732320 + index)
                source = self.add(game.engine, "Component Collector")
                target = self.add(game.engine, "Sol Ring", seat="C")
                target.tapped = tapped
                land = self.add(game.engine, "Island")
                self._begin(game, source)
                self._target(game, target, land)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self._reject(game, "B", choice=choice)
                self._reject(game, "A", choice="invalid")
                game = self.replay(game, load=True)
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": choice})
                self.assertIsNone(self.resolve(game))
                self.assertIs(result, game.state.cards[target.object_id].tapped)
                self.replay(game)

    def test_source_departure_keeps_damage_to_each_opponent_on_stack(self):
        game = self.session(732330)
        source = self.add(game.engine, "Brimstone Vandal")
        self.add(game.engine, "Island", seat="C")
        spell = self.add(game.engine, "Unsummon", zone="hand", seat="C")
        self._begin(game, source)
        self.cast_for(game, "C", spell, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        before = {seat: game.state.players[seat].life for seat in "ABCD"}
        self.resolve_top(game)
        for seat in "ABCD":
            self.assertEqual(before[seat] - int(seat != "A"), game.state.players[seat].life)
        self.replay(game, load=True)

    def test_discard_zero_one_or_two_draws_only_the_committed_count(self):
        for count, exile in ((0, False), (1, False), (2, False), (2, True)):
            with self.subTest(count=count, exile=exile):
                game = self.session(732340 + count)
                source = self.add(game.engine, "Obsessive Astronomer")
                if exile:
                    self.add(game.engine, "Rest in Peace", seat="D")
                self._begin(game, source)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                zones = game.state.players["A"].zones
                refs = [game.state.cards[oid].ref for oid in zones["hand"]]
                before = {zone: len(zones[zone]) for zone in ("hand", "library", "graveyard")}
                self._reject(game, "C", cards=refs[:1])
                self._reject(game, "A", cards=refs[:3])
                self._reject(game, "A", cards=refs[:1] * 2)
                for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    self.assertNotIn(refs[0], json.dumps(game.packet(principal, full=True)))
                game = self.replay(game, load=True)
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "cards": refs[:count]})
                self.assertIsNone(self.resolve(game))
                after = game.state.players["A"].zones
                self.assertEqual(before["hand"], len(after["hand"]))
                self.assertEqual(before["library"] - count, len(after["library"]))
                self.assertEqual(before["graveyard"] + (0 if exile else count), len(after["graveyard"]))
                destination = "exile" if exile else "graveyard"
                self.assertEqual(set(refs[:count]), {game.state.cards[oid].ref for oid in after[destination]})
                self.replay(game)

    def test_private_draw_on_both_transitions_and_reject_forged_toggle(self):
        game = self.session(732350)
        source = self.add(game.engine, "Firmament Sage")
        spells = [self.add(game.engine, "Shock", seat="B", zone="hand", ref=f"spell-{n}") for n in range(2)]
        for n in range(2):
            self.add(game.engine, "Mountain", seat="B", ref=f"red-{n}")
        for oid in tuple(game.state.players["B"].zones["hand"][:2]):
            game.engine.move_card(oid, "graveyard", log=False, semantic_events=False)
        self._begin(game, source)
        toggle, = (p for p in game.engine.semantics.programs_for_oracle(source.oracle_id) if p.event == DAY_TOGGLE_EVENT)
        for bad in (replace(toggle, event_condition=None),
                    replace(toggle, effects=[{**toggle.effects[0], "count": True}])):
            with self.assertRaises(ValueError):
                day_night_toggle_runtime_dependencies(bad)
        for designation in ("night", "day"):
            if designation == "day":
                self.until(game, lambda s: s.state.phase == "precombat_main" and s.state.active_player == "B")
                for spell in spells:
                    self.cast_for(game, "B", spell, ["D"])
                    self.resolve_top(game)
                self.until(game, lambda s: s.state.day_night == "day" and self.trigger_count(s, source))
            before = set(game.state.players["A"].zones["hand"])
            self.resolve_top(game)
            drawn, = set(game.state.players["A"].zones["hand"]) - before
            for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                self.assertNotIn(game.state.cards[drawn].ref, json.dumps(game.packet(principal, full=True)))
        self.replay(game, load=True)

    def test_unsupported_trigger_and_result_variants_remain_residual(self):
        record = self.db.lookup("Firmament Sage", fuzzy=False)
        for old, new in (("this creature enters", "another creature enters"),
                         ("day becomes night or night becomes day", "it becomes day"),
                         ("draw a card.", "draw two cards.")):
            with self.subTest(new=new):
                altered = replace(record, oracle_text=record.oracle_text.replace(old, new))
                result = compile_oracle_card(altered, capability_registry=self.registry, capability_profile="commander_review")
                self.assertNotEqual("exact", result.status)
