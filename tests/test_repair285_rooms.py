"""CR 709 and 713. Check the journal and physical commit boundaries."""
import unittest
from dataclasses import replace
from unittest.mock import patch

import test_assurance260_15 as angels
import test_impl247_19 as doors
from quorune import composition_departure_commit as commit
from quorune.engine import TURN_STEPS
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.zone_transitions import ZoneTransitionOwner


class RoomTests(unittest.TestCase):
    setUpClass = classmethod(doors.RoomResolutionTests.setUpClass.__func__)

    def test_repair285_rooms_RoomTests_journal(self):
        for count in (1, 2):
            game = self.fixture.session(2857090 + count)
            engine = game.engine
            player = game.state.players["A"]
            player.max_hand_size = len(player.zones["hand"])
            game.state.turn_history.draw_identity_history_version = 1
            cards = [self.fixture.add(engine, doors.LEFT + " // " + doors.RIGHT,
                                      ref=f"split{i}", zone="library") for i in range(count)]
            start = len(player.draw_history)
            with patch.object(engine, "_record_turn_history", wraps=engine._record_turn_history) as journal:
                engine._begin_draw_sequence("A", count, reason="draw", private=True)
                refs = [c.ref for c in cards]
                ids = [game.state.cards[c.object_id].logical_object_id for c in cards]
                self.assertEqual(refs[::-1], [row["object"] for row in player.draw_history[start:]])
                engine.state.phase_index = TURN_STEPS.index(("ending", "cleanup"))
                engine._enter_step()
                self.fixture.checkpoint(game)
                result = game.act("pilot:A", {"a": "discard", "cards": refs})
                self.assertTrue(result.ok, result.summary)
                for kind in ("card_drawn", "card_discarded"):
                    self.assertCountEqual(ids, [call.kwargs["object_incarnation"]
                        for call in journal.call_args_list if call.args and call.args[0] == kind
                        and call.kwargs["actor"] == "A"])
            self.fixture.replay(game)

    def test_bound_choice(self):
        witness = doors.RoomResolutionTests()
        witness.fixture = self.fixture
        witness.setUp()
        initial = authoritative_state_hash(witness.state)
        open_right, = witness.choices(doors.OPEN)
        class Forgery:
            def __eq__(self, other):
                return True
        forged = Forgery()
        forged.__dict__.update({name: getattr(open_right, name)
                                for name in open_right.__slots__})
        with self.assertRaises(ValueError):
            witness.commit(forged, doors.OPEN)
        with patch.dict(witness.item.context, targets_revalidated=True, target_groups={"target": []}):
            with self.assertRaises(ValueError):
                witness.commit(open_right, doors.OPEN)
        self.assertEqual(initial, authoritative_state_hash(witness.state))
        witness.commit(open_right, doors.OPEN)
        witness.commit(witness.choices(doors.LOCK)[1], doors.LOCK)
        self.assertEqual([("room.door_unlocked", "B", doors.RIGHT),
                          ("room.fully_unlocked", "B", None),
                          ("room.door_locked", "B", doors.RIGHT)], witness.events())


class PhysicalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        class Fixture(angels.MeldCommanderTests):
            pass
        Fixture.setUpClass()
        cls.addClassCleanup(Fixture.tearDownClass)
        cls.fixture = Fixture()

    def test_mixed_snapshots_rollback(self):
        game, root, leader, other, _ = self.fixture.meld(angels.GISELA)
        owner = ZoneTransitionOwner(game.engine)
        def move():
            owner.depart_composition(root, "graveyard", physical_order=(other, leader),
                                     chooser="A", actor="C", reason="Physical departure")
        original = commit._physical_departure
        def stale(part, parent):
            return replace(original(part, parent), logical_object_id="other@7")
        initial = authoritative_state_hash(game.state)
        with patch.object(commit, "_physical_departure", stale):
            with self.assertRaisesRegex(GameRuleError, "identity or destination"):
                move()
        self.assertEqual(initial, authoritative_state_hash(game.state))
        history = game.state.turn_history
        history.arrival_history_version = history.graveyard_type_history_version = history.departure_history_version = 1
        start = len(history.events)
        move()
        kinds = [event.kind for event in game.state.turn_history.events[start:]]
        self.assertEqual(1, kinds.count("permanent_left"))
        self.assertEqual(2, kinds.count("card_arrived_graveyard"))

    def test_competing_library(self):
        from quorune.composition_replacements import validate_composition_replacements
        for designated in (angels.BRUNA, angels.GISELA):
            for decline in (False, True):
                game, root, leader, other, _ = self.fixture.meld(designated)
                snapshot = angels.capture_zone_change_replacement_snapshot(game.engine, ((root, "graveyard"),))
                subject, = snapshot.subjects
                commands = angels.commander_hand_library_replacement_effects(subject, maximum_destination_changes=1)
                redirects = tuple(angels.ReplacementEffect(
                    "send-" + zone, "fixture:" + zone, "zone.change", angels.ReplacementClass.OTHER,
                    {"destination": "graveyard"}, (angels.SetField("destination", zone),))
                    for zone in ("library", "exile"))
                command, = (e.effect_id for e in commands if e.effect_id.endswith(":epoch:1"))
                prepared = angels.prepare_zone_change_replacement_snapshot(
                    replace(snapshot, effects=(*redirects, *commands)),
                    selections=("send-library", ("decline:" if decline else "") + command),
                    host=game.engine)[root]
                event = prepared.event
                with self.assertRaises((GameRuleError, ValueError)):
                    validate_composition_replacements(replace(prepared, event=replace(
                        event, applied_effects=event.applied_effects + ("send-library",))))
                ZoneTransitionOwner(game.engine).depart_composition(
                    root, "graveyard", physical_order=(other, leader), chooser="A", actor="C",
                    reason="Competing replacements", prepared_replacement=prepared)
                self.assertEqual("library", game.state.cards[other].zone)
                self.assertEqual("library" if decline else "command", game.state.cards[leader].zone)
                self.fixture.assert_leader(game, leader)
