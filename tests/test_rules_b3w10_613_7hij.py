"""CR 613.7h, 613.7i, 613.7j timestamp allocation, ordering, and replay tests."""
from __future__ import annotations

import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from quorune.command_sources import Ability as CommandAbility
from quorune.conspiracies import ConspiracyGame, ConspiracyPlacement, ConspiracyTable
from quorune.draft import DraftPreparation
from quorune.engine import CommanderEngine
from quorune.errors import GameRuleError
from quorune.hidden_agenda import SecretNameCommitment
from quorune.model import CardInstance, GameConfig, GameState, OwnerControlledCommandCard, PlayerState
from quorune.planar import PlanarSetup
from quorune.rules.planes import (
    Ability as PlanarAbilityKind,
    CommandCard,
    PlanarAbility,
    PlanarAbilitySource,
    PlanarController,
    PlanarRef,
    PlanarState,
    Position,
    next_planar_timestamp,
)
from quorune.schemes import Exposure, Function, SchemeEngine, SchemeText
from quorune.variant_setup import Card, Kind, Profile, Seat, VariantSetup
from quorune.vanguard import Avatar, VanguardEngine, VanguardTable
from tests.test_schemes import BLANK, main as scheme_main, table as scheme_table
from tests.test_vanguard_avatar import EmptyCatalog, fixture as vanguard_fixture


def _make_state(game_id: str, seats: tuple[str, ...], *, format_name: str = "planechase", seed: int = 7, clock: int = 0) -> GameState:
    return GameState(
        game_id=game_id,
        config=GameConfig(format_name=format_name, seed=seed),
        players={seat: PlayerState(seat, seat, life=20) for seat in seats},
        cards={},
        deck_names={},
        commander_oracle_ids={seat: [] for seat in seats},
        turn_order=list(seats),
        current_turn=None,
        last_normal_turn_player=None,
        timestamp_sequence=clock,
    )


def _conspiracy_setup(seats: tuple[str, ...] = ("A", "B", "C", "D"), seed: int = 91):
    seat_objs = []
    notes = []
    for seat in seats:
        up_card = Card(f"up-{seat}", f"Backup Plan", Kind.CONSPIRACY)
        down_card = Card(f"down-{seat}", f"Unexpected Potential", Kind.CONSPIRACY, hidden_agenda=True)
        seat_objs.append(Seat(seat, sideboard=(up_card, down_card), selected=(up_card.uid, down_card.uid)))
        notes.append(SecretNameCommitment(down_card.uid, f"inc-{seat}", "linked", seat, ("Opt",)))
    placement = ConspiracyPlacement.place(tuple(seat_objs), seed)
    return placement, tuple(notes)


def _conspiracy_table(seats: tuple[str, ...] = ("A", "B", "C", "D"), seed: int = 91, *, initial_clock: int = 0):
    placement, notes = _conspiracy_setup(seats, seed)
    libraries = tuple(tuple(f"Island {i}" for i in range(40)) for _ in seats)
    prep = DraftPreparation(placement, libraries, ())
    table = ConspiracyTable(prep, notes)
    order = placement.setup.turn_order

    def opener(libs, static_sources):
        state = _make_state("conspiracy-test", order, format_name=placement.setup.profile.value, seed=seed, clock=initial_clock)
        state.started = True
        state.active_player = order[0]
        state.priority_player = order[0]
        return state

    return table, opener, order


class Cr6137hijTimestampTests(unittest.TestCase):
    # ------------------------------------------------------------------
    # CR 613.7h — Plane, Phenomenon, and Scheme timestamps
    # ------------------------------------------------------------------

    def test_b3w10_613_7h_plane_and_phenomenon_positive_order_and_reentry(self):
        state = _make_state("planar-pos", ("A", "B", "C", "D"), clock=5)
        plane_a = PlanarRef("z-plane")
        phenom = PlanarRef("a-phenomenon")
        plane_b = PlanarRef("m-plane")
        ps = PlanarState(
            PlanarController(("A", "B", "C", "D"), "A"),
            (
                CommandCard(plane_a, "A", False, Position.DECK),
                CommandCard(phenom, "B", True, Position.DECK),
                CommandCard(plane_b, "C", False, Position.DECK),
            ),
        )
        # UID sort puts a-phenomenon before z-plane, but face-up order must follow timestamps.
        ps = ps.turn_face_up(plane_a, state=state)
        ps = ps.turn_face_up(phenom, state=state)
        ps = ps.turn_face_up(plane_b, state=state)
        self.assertEqual(state.timestamp_sequence, 8)
        self.assertEqual(ps.timestamp_of(plane_a), 6)
        self.assertEqual(ps.timestamp_of(phenom), 7)
        self.assertEqual(ps.timestamp_of(plane_b), 8)
        ordered = ps.face_up_in_timestamp_order(PlanarAbilityKind.STATIC)
        self.assertEqual([s.ref for s in ordered], [plane_a, phenom, plane_b])
        self.assertEqual([s.timestamp for s in ordered], [6, 7, 8])

        # Conceal plane_a and turn it face up again -> new generation, later timestamp.
        ps = ps.transition(plane_a, Position.DECK)
        self.assertIsNone(ps.timestamp_of(PlanarRef("z-plane", 1)))
        renewed = PlanarRef("z-plane", 1)
        ps = ps.turn_face_up(renewed, state=state)
        self.assertEqual(ps.timestamp_of(renewed), 9)
        self.assertEqual(state.timestamp_sequence, 9)
        ordered_after = ps.face_up_in_timestamp_order()
        self.assertEqual([s.ref for s in ordered_after], [phenom, plane_b, renewed])
        self.assertEqual([s.timestamp for s in ordered_after], [7, 8, 9])

    def test_b3w10_613_7h_plane_opening_uses_state_clock(self):
        seats = tuple(
            Seat(name, tuple(Card(f"{name}-{i}", f"Plane {i}", Kind.PLANE, nontraditional=True) for i in range(10)))
            for name in "ABCD"
        )
        die = ("chaos", "planeswalker") + ("blank",) * 4
        plan = VariantSetup.resolve(Profile.PLANECHASE, seats, 162, die=die)
        state = _make_state("opening-plane", plan.turn_order, seed=162, clock=3)
        for player in state.players.values():
            player.mulligan_status = "kept"
        opened = PlanarSetup.finish_opening(plan, state)
        ps = PlanarState.from_opening(opened, state=state)
        self.assertEqual(state.timestamp_sequence, 4)
        ordered = ps.face_up_in_timestamp_order()
        self.assertEqual(len(ordered), 1)
        self.assertEqual(ordered[0].timestamp, 4)
        self.assertEqual(ps.sources(PlanarAbilityKind.STATIC)[0].timestamp, 4)

    def test_b3w10_613_7h_plane_negative_rejections(self):
        plane = PlanarRef("p1")
        hidden = PlanarRef("p2")
        # Non-face-up cards cannot carry timestamps.
        for pos in (Position.DECK, Position.REVEALED_IN_DECK):
            with self.assertRaises(ValueError):
                CommandCard(hidden, "A", False, pos, timestamp=1)
        # Invalid timestamp values.
        for bad in (0, -1, True, False, 1.5, "1"):
            with self.assertRaises(ValueError):
                CommandCard(plane, "A", False, Position.FACE_UP, timestamp=bad)
            with self.assertRaises(ValueError):
                PlanarAbilitySource(plane, "A", timestamp=bad)
        # Invalid clock states.
        for bad_clock in (-1, True, "0", None):
            bad_state = type("BadState", (), {"timestamp_sequence": bad_clock})()
            with self.assertRaises(ValueError):
                next_planar_timestamp(bad_state)
        # Duplicate face-up timestamps rejected.
        with self.assertRaises(ValueError):
            PlanarState(
                PlanarController(("A", "B"), "A"),
                (
                    CommandCard(plane, "A", False, Position.FACE_UP, timestamp=2),
                    CommandCard(hidden, "B", False, Position.FACE_UP, timestamp=2),
                ),
            )
        # Missing face-up timestamp rejected by face_up_in_timestamp_order.
        un_stamped = PlanarState(
            PlanarController(("A", "B"), "A"),
            (
                CommandCard(plane, "A", False, Position.FACE_UP),
                CommandCard(hidden, "B", False, Position.DECK),
            ),
        )
        with self.assertRaisesRegex(ValueError, "Missing planar timestamp"):
            un_stamped.face_up_in_timestamp_order()
        # Multiple timestamp sources rejected.
        good_state = _make_state("multi-src", ("A", "B"))
        with self.assertRaises(ValueError):
            un_stamped.transition(hidden, Position.FACE_UP, timestamp=1, state=good_state)
        # Timestamp on transition to REVEALED_IN_DECK rejected.
        with self.assertRaises(ValueError):
            un_stamped.transition(hidden, Position.REVEALED_IN_DECK, timestamp=1)
        # Timestamp on transition to DECK rejected.
        with self.assertRaises(ValueError):
            un_stamped.transition(plane, Position.DECK, timestamp=1)

    def test_b3w10_613_7h_plane_multiplayer_departure_and_json_roundtrip(self):
        state = _make_state("planar-mp", ("A", "B", "C", "D"))
        refs = [PlanarRef(f"plane-{s}") for s in "ABCD"]
        printed = (PlanarAbility("static-a", PlanarAbilityKind.STATIC),)
        ps = PlanarState(
            PlanarController(("A", "B", "C", "D"), "A"),
            tuple(CommandCard(ref, seat, seat == "C", Position.DECK, printed) for ref, seat in zip(refs, "ABCD")),
        )
        for ref in (refs[3], refs[1], refs[2], refs[0]):
            ps = ps.turn_face_up(ref, state=state)
        payload = json.dumps(ps.to_dict(), sort_keys=True)
        restored = PlanarState.from_dict(json.loads(payload))
        self.assertEqual(restored, ps)
        self.assertEqual(
            [(s.ref, s.timestamp) for s in restored.face_up_in_timestamp_order()],
            [(refs[3], 1), (refs[1], 2), (refs[2], 3), (refs[0], 4)],
        )
        after_dep = restored.before_departure(("A", "C"))
        self.assertEqual(after_dep.control.seat, "B")
        self.assertEqual(
            [(s.ref, s.controller, s.timestamp) for s in after_dep.face_up_in_timestamp_order()],
            [(refs[3], "B", 1), (refs[1], "B", 2)],
        )

    def test_b3w10_613_7h_scheme_positive_reentry_negative_and_replay(self):
        ongoing = SchemeText(True, ((Function.STATIC, "limit"),), oracle_id="sch-oracle", extra_maximum=1)

        def run():
            host = scheme_table(ongoing, ongoing, ongoing, rumble=True)
            before_clock = host.state.timestamp_sequence
            host.set_scheme_in_motion("D")
            host.set_scheme_in_motion("B")
            host.set_scheme_in_motion("A")
            first, second, third = host.schemes.exposed
            self.assertEqual(
                [host.scheme_timestamp(f.source) for f in (first, second, third)],
                [before_clock + 1, before_clock + 2, before_clock + 3],
            )
            # Projection card carries the exact matching CR 613.7h zone_timestamp.
            for face in (first, second, third):
                self.assertEqual(host.state.cards[face.source].zone_timestamp, face.timestamp)
            self.assertEqual(host.exposed_in_timestamp_order(), (first, second, third))

            # Abandon and re-expose D's scheme -> new source handle and strictly later timestamp.
            host.abandon_scheme(first.source)
            with self.assertRaises(ValueError):
                host.scheme_timestamp(first.source)
            host.set_scheme_in_motion("D")
            renewed = host.schemes.exposed[-1]
            self.assertGreater(host.scheme_timestamp(renewed.source), host.scheme_timestamp(third.source))
            self.assertEqual(host.exposed_in_timestamp_order(), (second, third, renewed))

            # Tampered projection zone_timestamp fails closed and rolls back.
            snap = host.state.to_dict()
            with self.assertRaises(ValueError), host.transaction():
                host.state.cards[second.source].zone_timestamp = 999
                host.scheme_timestamp(second.source)
            self.assertEqual(host.state.to_dict(), snap)

            # Missing timestamp fails closed.
            with self.assertRaises(ValueError):
                Exposure("src", "A", "uid", timestamp=0)
            with self.assertRaises(ValueError):
                Exposure("src", "A", "uid", timestamp=True)
            saved_schemes = host.schemes
            saved_second_ts = host.state.cards[second.source].zone_timestamp
            host.schemes = replace(saved_schemes, exposed=(replace(second, timestamp=None), third, renewed))
            try:
                with self.assertRaisesRegex(ValueError, "Scheme projection changed"):
                    host.scheme_timestamp(second.source)
                host.state.cards[second.source].zone_timestamp = 0
                with self.assertRaisesRegex(ValueError, "Missing scheme timestamp"):
                    host.scheme_timestamp(second.source)
                with self.assertRaisesRegex(ValueError, "Missing scheme timestamp"):
                    host.exposed_in_timestamp_order()
                # Duplicate timestamps fail closed too.
                host.schemes = replace(saved_schemes, exposed=(replace(second, timestamp=third.timestamp), third, renewed))
                host.state.cards[second.source].zone_timestamp = third.timestamp
                with self.assertRaisesRegex(ValueError, "Duplicate scheme timestamp"):
                    host.exposed_in_timestamp_order()
            finally:
                host.schemes = saved_schemes
                host.state.cards[second.source].zone_timestamp = saved_second_ts

            return host.schemes, host.state.timestamp_sequence, [f.timestamp for f in host.exposed_in_timestamp_order()]

        self.assertEqual(run(), run())

    def test_b3w10_613_7h_scheme_rejected_motion_does_not_spend_timestamp(self):
        host = scheme_table(BLANK, rumble=False)
        before_clock = host.state.timestamp_sequence
        with self.assertRaises(ValueError):
            host.set_scheme_in_motion("B")
        self.assertEqual(host.state.timestamp_sequence, before_clock)

    # ------------------------------------------------------------------
    # CR 613.7i — Vanguard start-of-game timestamps
    # ------------------------------------------------------------------

    def test_b3w10_613_7i_vanguard_apnap_start_timestamps_and_json_roundtrip(self):
        plan, bindings, state = vanguard_fixture("ABCD", abilities=True)
        # Seed a non-zero clock to prove allocation never hardcodes 1..N.
        state.timestamp_sequence = 10
        # Shuffle plan.command relative to plan.turn_order to verify APNAP ordering (CR 613.7m).
        host = VanguardEngine.deal(EmptyCatalog(), state, plan=plan, bindings=bindings)
        table = host.table
        order = plan.turn_order
        stamps = [table.avatar_timestamp(seat) for seat in order]
        self.assertEqual(stamps, [11, 12, 13, 14])
        self.assertEqual(
            [card.owner for card in table.avatars_in_timestamp_order()],
            list(order),
        )
        # public_avatars() retains its exact public schema.
        for row in table.public_avatars():
            self.assertEqual(set(row), {"name", "ref", "owner", "controller", "beside_library", "face_up", "zone"})

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "vanguard.json"
            host.save(path)
            reloaded = VanguardEngine.load(EmptyCatalog(), path, plan=plan, bindings=bindings)
            self.assertEqual(reloaded.state.timestamp_sequence, host.state.timestamp_sequence)
            self.assertEqual(
                [reloaded.table.avatar_timestamp(s) for s in order],
                stamps,
            )
            self.assertEqual(
                [c.owner for c in reloaded.table.avatars_in_timestamp_order()],
                list(order),
            )

    def test_b3w10_613_7i_vanguard_negative_rejections(self):
        plan, bindings, state = vanguard_fixture("AB")
        state.timestamp_sequence = -5
        with self.assertRaises(ValueError):
            VanguardTable.open_table(plan, bindings, CommanderEngine(EmptyCatalog(), state))

        plan2, bindings2, state2 = vanguard_fixture("AB")
        table = VanguardTable.open_table(plan2, bindings2, CommanderEngine(EmptyCatalog(), state2))
        first_seat, second_seat = plan2.turn_order
        first_uid = next(z.placed[0].uid for z in plan2.command if z.owner == first_seat)
        second_uid = next(z.placed[0].uid for z in plan2.command if z.owner == second_seat)

        # Missing timestamp (0) fails closed.
        saved = table.state.cards[first_uid].zone_timestamp
        table.state.cards[first_uid].zone_timestamp = 0
        with self.assertRaisesRegex(GameRuleError, "Missing vanguard"):
            table.avatar_timestamp(first_seat)
        with self.assertRaisesRegex(GameRuleError, "Missing vanguard"):
            table.avatars_in_timestamp_order()
        table.state.cards[first_uid].zone_timestamp = saved

        # Duplicate timestamp fails closed.
        saved_second = table.state.cards[second_uid].zone_timestamp
        table.state.cards[second_uid].zone_timestamp = saved
        with self.assertRaisesRegex(GameRuleError, "Duplicate vanguard"):
            table.avatars_in_timestamp_order()
        table.state.cards[second_uid].zone_timestamp = saved_second

    # ------------------------------------------------------------------
    # CR 613.7j — Conspiracy start-of-game and face-up timestamps
    # ------------------------------------------------------------------

    def test_b3w10_613_7j_conspiracy_start_and_reveal_ordering(self):
        table, opener, order = _conspiracy_table(("A", "B", "C", "D"), seed=91, initial_clock=20)
        # Before start, timestamps are unavailable.
        with self.assertRaises(ValueError):
            table.timestamp_of(order[0], 0)
        table.start(shuffle_and_open=opener)
        game, state = table._current()
        # Every placed conspiracy (both face-up slot 0 and face-down slot 1) receives a timestamp
        # in APNAP turn order starting at order[0], then slot order within each seat.
        expected = 21
        for seat in order:
            for slot in (0, 1):
                self.assertEqual(table.timestamp_of(seat, slot), expected)
                expected += 1
        self.assertEqual(state.timestamp_sequence, 28)

        # Only face-up conspiracies (slot 0) are active static sources initially.
        initial_static = table.sources_in_timestamp_order(CommandAbility.STATIC)
        self.assertEqual([(s.owner, s.slot) for s in initial_static], [(seat, 0) for seat in order])

        # Reveal order[-1]'s face-down hidden-agenda conspiracy -> receives a NEW later timestamp!
        actor = order[-1]
        state.priority_player = actor
        old_stamp = table.timestamp_of(actor, 1)
        table.reveal(actor, 1)
        new_stamp = table.timestamp_of(actor, 1)
        self.assertEqual(new_stamp, 29)
        self.assertGreater(new_stamp, old_stamp)
        after_static = table.sources_in_timestamp_order(CommandAbility.STATIC)
        self.assertEqual(
            [(s.owner, s.slot) for s in after_static],
            [(seat, 0) for seat in order] + [(actor, 1)],
        )

    def test_b3w10_613_7j_conspiracy_negative_and_replay_determinism(self):
        placement, notes = _conspiracy_setup(("A", "B", "C", "D"), seed=91)
        sealed = placement.seal(notes)
        with self.assertRaisesRegex(ValueError, "Missing conspiracy timestamp"):
            sealed.timestamp_of("A", 0)
        # Invalid timestamp tuples fail closed in __post_init__.
        for bad_ts in (
            ((("A", 0), 0),),
            ((("A", 0), True),),
            ((("A", 0), 1), (("A", 0), 2)),
            ((("A", 0), 1), (("B", 0), 1)),
        ):
            with self.assertRaises(ValueError):
                replace(sealed, timestamps=bad_ts)

        # Rejected reveals must NOT consume a timestamp from state.timestamp_sequence.
        table, opener, order = _conspiracy_table(("A", "B", "C", "D"), seed=91)
        table.start(shuffle_and_open=opener)
        _, state = table._current()
        clock_before = state.timestamp_sequence
        state.priority_player = order[0]
        for bad_actor, bad_slot in ((order[1], 1), (order[0], 0), (order[0], 5)):
            with self.assertRaises(ValueError):
                table.reveal(bad_actor, bad_slot)
            self.assertEqual(state.timestamp_sequence, clock_before)

        # Departed seat and finished game fail closed.
        game, _ = table._current()
        departed = game.depart(order[0])
        with self.assertRaises(ValueError):
            departed.timestamp_of(order[0], 0)
        finished = game.finish()
        with self.assertRaises(ValueError):
            finished.timestamp_of(order[1], 0)

        # Replay determinism across independent runs and JSON round-trip.
        def run():
            t, op, ord_seats = _conspiracy_table(("A", "B", "C", "D"), seed=91)
            t.start(shuffle_and_open=op)
            _, st = t._current()
            for actor in (ord_seats[2], ord_seats[0]):
                st.priority_player = actor
                t.reveal(actor, 1)
            g, st = t._current()
            raw = json.dumps(
                {
                    "timestamp_sequence": st.timestamp_sequence,
                    "timestamps": [[seat, slot, stamp] for (seat, slot), stamp in g.timestamps],
                    "order": [[s.owner, s.slot] for s in t.sources_in_timestamp_order(CommandAbility.STATIC)],
                },
                sort_keys=True,
            )
            return json.loads(raw)

        self.assertEqual(run(), run())

    # ------------------------------------------------------------------
    # Cross-rule interaction: 613.7i + 613.7j + 613.7h on one GameState clock
    # ------------------------------------------------------------------

    def test_b3w10_613_7hij_shared_clock_total_order_interaction(self):
        # 1. Start-of-game Vanguard cards (CR 613.7i)
        plan, bindings, state = vanguard_fixture("ABCD")
        host = VanguardEngine.deal(EmptyCatalog(), state, plan=plan, bindings=bindings)
        vg_stamps = [host.table.avatar_timestamp(s) for s in plan.turn_order]

        # 2. Start-of-game Conspiracies (CR 613.7j) sharing the same GameState clock
        placement, notes = _conspiracy_setup(("A", "B", "C", "D"), seed=91)
        consp = placement.seal(notes).start(state=state)
        consp_start_stamps = [consp.timestamp_of(s, slot) for s in placement.setup.turn_order for slot in (0, 1)]

        # 3. Plane and phenomenon turned face up after game start (CR 613.7h)
        p_ref = PlanarRef("plane-1")
        ph_ref = PlanarRef("phenom-1")
        ps = PlanarState(
            PlanarController(("A", "B", "C", "D"), "A"),
            (
                CommandCard(p_ref, "A", False, Position.DECK),
                CommandCard(ph_ref, "B", True, Position.DECK),
            ),
        )
        ps = ps.turn_face_up(p_ref, state=state)
        ps = ps.turn_face_up(ph_ref, state=state)
        plane_stamp = ps.timestamp_of(p_ref)
        phenom_stamp = ps.timestamp_of(ph_ref)

        # 4. Face-down conspiracy turned face up later (CR 613.7j)
        consp = consp.reveal("B", "B", 1, state=state)
        reveal_stamp = consp.timestamp_of("B", 1)

        all_stamps = [*vg_stamps, *consp_start_stamps, plane_stamp, phenom_stamp, reveal_stamp]
        self.assertEqual(all_stamps, sorted(all_stamps))
        self.assertEqual(len(set(all_stamps)), len(all_stamps))
        self.assertEqual(state.timestamp_sequence, reveal_stamp)


if __name__ == "__main__":
    unittest.main()
