from dataclasses import replace
from random import Random
import unittest

from quorune.game_frame import GameFrame, Position
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.variant_setup import Card, Kind, Profile, Seat, VariantSetup


def _parent(profile=Profile.COMMANDER):
    seats = []
    for seat in "ABCD":
        supplement = ()
        if profile is Profile.PLANECHASE:
            supplement = tuple(Card(f"{seat}-secret-{i}", f"Plane {seat} {i}", Kind.PLANE, True)
                               for i in range(10))
        elif profile is Profile.RUMBLE:
            supplement = tuple(Card(f"{seat}-scheme-{i}", f"Scheme {seat} {i}", Kind.SCHEME, True)
                               for i in range(20))
        elif profile is Profile.VANGUARD:
            supplement = (Card(f"{seat}-avatar", f"Avatar {seat}", Kind.VANGUARD, True),)
        seats.append(Seat(seat, supplement))
    die = ("planeswalker", "chaos") + ("blank",) * 4 if profile is Profile.PLANECHASE else ()
    plan = VariantSetup.resolve(profile, tuple(seats), 12, die=die)
    players = {s: PlayerState(s, s) for s in "ABCD"}
    state = GameState(
        "parent", GameConfig(seed=12), players, {}, {s: s for s in players},
        {s: [] for s in players}, list(players), None, None, revision=3,
    )
    for seat, player in players.items():
        for i in range(10):
            uid = f"{seat}{i}"
            zone = "library" if i < 8 else ("hand" if i == 8 else "battlefield")
            state.cards[uid] = CardInstance(uid, uid, uid, uid, seat, seat, zone)
            player.zones[zone].append(uid)
        if plan.uses_commander_rules:
            uid = f"{seat}-leader"
            zone = "battlefield" if seat == "C" else "command"
            state.cards[uid] = CardInstance(
                uid, uid, uid, uid, seat, seat, zone, is_commander=True,
                commander_designation_id=f"commander:{seat}:1",
            )
            state.commander_oracle_ids[seat].append(uid)
            player.zones[zone].append(uid)
    state.cards["mark"] = CardInstance(
        "mark", "mark", "mark", "mark", "A", "A", "command", object_kind="emblem",
    )
    players["A"].zones["command"].append("mark")
    players["A"].poison = 5
    state.stack.append(StackItem(
        "saved", "s", "ability", "B", "Resolving", source_object_id="A9",
        context={"currently_resolving": True},
    ))
    return Position(state, plan)


def _start(position, **kwargs):
    return GameFrame.begin(position, stack_id="saved", seed=84, revision=3, **kwargs)


def _finish(state, item, winner):
    assert item.stack_id == "saved" and winner == "B"
    state.stack.pop()


def _end(frame, setup=None, finish=_finish, release=lambda state: None):
    state = frame.opening.state.transaction_snapshot()
    state.game_over = True
    state.winner = "B"
    return frame.resume(Position(state, setup or frame.opening.setup),
                        revision=0, finish=finish, release=release)


class TransferTests(unittest.TestCase):
    def test_four_private_decks_and_exposed_plane_after_reload(self):
        position = _parent(Profile.PLANECHASE)
        exposed = position.setup.command[0].reveal_after(0)
        position = replace(position, setup=position.setup.with_zone(exposed))
        frame = _start(position)
        replay = _start(replace(position, state=GameState.from_dict(position.state.to_dict())))
        plan = frame.opening.setup
        self.assertEqual(plan, replay.opening.setup)
        self.assertEqual(frame.opening.state.turn_order, list(plan.turn_order))
        self.assertEqual(plan.first, Random("84|variant|first").choice(list("ABCD")))
        for seat in "ABCD":
            self.assertEqual(plan.view(seat), replay.opening.setup.view(seat))
            self.assertNotIn("Plane ", repr(plan.view(seat)))
            self.assertNotIn("secret", repr(plan.view(seat)))
            self.assertEqual(frame.opening.state.players[seat].zones["library"],
                             replay.opening.state.players[seat].zones["library"])
        for parent, zone in zip(position.setup.command, plan.command, strict=True):
            expected = list(parent.deck)
            Random(f"84|{zone.owner}|supplement").shuffle(expected)
            self.assertEqual(zone.deck, tuple(expected))
            self.assertFalse(zone.placed)
        self.assertEqual(exposed.placed, position.setup.command[0].placed)
        self.assertNotIn(exposed.placed[0], plan.command[0].deck)

    def test_bottom_detached_before_shuffle_excluding_unrelated_plane(self):
        position = _parent(Profile.PLANECHASE)
        exposed = position.setup.command[0].reveal_after(0)
        frame = _start(replace(position, setup=position.setup.with_zone(exposed)))
        plan = frame.opening.setup
        detached = plan.command[0].reveal_after(2)
        other = Card("outside", "Unrelated", Kind.PLANE, True)
        plan = plan.with_zone(replace(detached, placed=detached.placed + (other,)))
        restored = _end(frame, plan).setup.command[0]
        expected = list(detached.deck + detached.placed)
        Random("84|A|return").shuffle(expected)
        self.assertEqual(restored.deck, tuple(expected))
        self.assertEqual(restored.placed, exposed.placed)
        self.assertNotIn(other, restored.deck)

    def test_vanguards_round_trip_without_emblem(self):
        position = _parent(Profile.VANGUARD)
        frame = _start(position)
        self.assertNotIn("mark", frame.opening.state.cards)
        self.assertEqual(frame.opening.setup.command, position.setup.command)
        restored = _end(frame)
        self.assertEqual(restored.setup, position.setup)
        self.assertEqual(restored.state.players["A"].zones["command"], ["mark"])
        for zone in restored.setup.command:
            self.assertEqual(zone.placed[0].kind, Kind.VANGUARD)
            self.assertNotIn(zone.placed[0].uid, restored.state.cards)

    def test_commander_transfer_and_owned_phased_exiled_returns(self):
        position = _parent()
        frame = _start(position)
        child = frame.opening.state
        self.assertNotIn("C-leader", child.cards)
        self.assertNotIn("A8", child.cards)
        self.assertNotIn("A9", child.cards)
        self.assertEqual(child.players["A"].poison, 0)
        child.players["A"].poison = 9
        self.assertEqual(child.players["A"].zones["command"], ["A-leader"])
        child.players["A"].zones["command"].remove("A-leader")
        child.players["A"].zones["exile"].append("A-leader")
        child.cards["A-leader"].zone = "exile"
        child.players["A"].zones["library"].remove("A0")
        child.players["D"].zones["battlefield"].append("A0")
        borrowed = child.cards["A0"]
        borrowed.zone, borrowed.controller, borrowed.phased_out = "battlefield", "D", True
        borrowed.counters["test"] = 4
        child.players["B"].zones["library"].remove("B1")
        child.players["B"].zones["command"].append("B1")
        child.cards["B1"].zone = "command"
        result = _end(frame).state
        self.assertEqual(result.players["A"].poison, 5)
        self.assertIn("A-leader", result.players["A"].zones["library"])
        self.assertIn("B-leader", result.players["B"].zones["command"])
        self.assertIn("C-leader", result.players["C"].zones["battlefield"])
        self.assertNotIn("B1", result.cards)
        self.assertIn("A0", result.players["A"].zones["library"])
        self.assertFalse(result.cards["A0"].phased_out)
        self.assertFalse(result.cards["A0"].counters)
        self.assertEqual(result.cards["A0"].controller, "A")
        self.assertEqual(position.state.cards["A-leader"].zone, "command")

    def test_mismatched_deck_and_foreign_result_do_not_publish(self):
        frame = _start(_parent(Profile.PLANECHASE))
        plan = frame.opening.setup
        zone = plan.command[1]
        published = []
        with self.assertRaises(ValueError):
            _end(frame, plan.with_zone(replace(zone, deck=zone.deck[:-1])), release=published.append)
        foreign = _start(_parent(Profile.PLANECHASE)).opening.state
        foreign.game_id = "foreign"
        foreign.game_over, foreign.winner = True, "A"
        with self.assertRaises(ValueError):
            frame.resume(Position(foreign, plan), revision=0, finish=_finish, release=published.append)
        self.assertFalse(published)
        self.assertEqual(len(_end(frame).setup.command[1].deck), 10)

    def test_stale_revision_countered_and_reassigned_card_rejected(self):
        position = _parent()
        before = position.state.to_dict()
        with self.assertRaises(ValueError):
            GameFrame.begin(position, stack_id="saved", revision=2, seed=84)
        self.assertEqual(position.state.to_dict(), before)
        frame = _start(position)
        frame.opening.state.cards["A0"].oracle_id = "forged"
        with self.assertRaises(ValueError):
            _end(frame)
        self.assertEqual(position.state.to_dict(), before)
        position.state.stack.clear()
        with self.assertRaises(ValueError):
            _start(position)

    def test_failed_tail_aborts_and_saved_instruction_precedes_trigger_release(self):
        position = _parent()
        position.state.players["A"].zones["battlefield"].remove("A9")
        del position.state.cards["A9"]
        frame = _start(position)
        events = []

        def fail(state, item, winner):
            state.players["A"].life = 1
            raise ValueError("unresolved choice")

        def finish(state, item, winner):
            self.assertNotIn(item.source_object_id, state.cards)
            self.assertIsNone(state.priority_player)
            self.assertEqual(state.players["A"].life, 40)
            _finish(state, item, winner)
            events.append(("finish", winner))

        def release(state):
            self.assertFalse(state.stack)
            events.append(("triggers", None))

        with self.assertRaises(ValueError):
            _end(frame, finish=fail, release=release)
        _end(frame, finish=finish, release=release)
        self.assertEqual(events, [("finish", "B"), ("triggers", None)])

    def test_restart_uses_controller_and_every_remaining_seat(self):
        position = _parent()
        position.state.players["C"].in_game = False
        frame = _start(position, restart=True)
        new = frame.opening.state
        self.assertEqual(new.turn_order, ["B", "D", "A"])
        self.assertEqual(set(new.players), {"A", "B", "D"})
        self.assertFalse(new.game_over or new.draw or new.winner)
        self.assertNotIn("C-leader", new.cards)
        self.assertIn("A9", new.players["A"].zones["library"])
        self.assertFalse(new.stack)
        with self.assertRaises(ValueError):
            _end(frame)

    def test_rumble_moves_each_deck_without_main_active_schemes(self):
        position = _parent(Profile.RUMBLE)
        plan, active = position.setup.set_top_scheme_in_motion("B")
        frame = _start(replace(position, setup=plan))
        self.assertEqual([len(zone.deck) for zone in frame.opening.setup.command], [20, 19, 20, 20])
        child, detached = frame.opening.setup.set_top_scheme_in_motion("B")
        self.assertNotEqual(active.uid, detached.uid)
        restored = _end(frame, child).setup.command[1]
        self.assertEqual(restored.placed, (active,))
        self.assertIn(detached, restored.deck)
        self.assertNotIn(active, restored.deck)
        with self.assertRaises(ValueError):
            frame.deal(None)

    def test_duplicate_physical_id_across_variant_and_game_rejected(self):
        position = _parent(Profile.PLANECHASE)
        zone = position.setup.command[2]
        duplicate = replace(zone.deck[0], uid="B0")
        plan = position.setup.with_zone(replace(zone, deck=(duplicate,) + zone.deck[1:]))
        with self.assertRaises(ValueError):
            _start(replace(position, setup=plan))
        self.assertEqual(len(position.state.players["B"].zones["library"]), 8)

    def test_unfinished_parent_resolution_cannot_queue_deferred_triggers(self):
        frame = _start(_parent())
        published = []
        with self.assertRaises(ValueError):
            _end(frame, finish=lambda *_: None, release=published.append)
        self.assertFalse(published)
