"""CR 901.2-4 through private Planechase setup and the live command owner."""
from copy import deepcopy
from dataclasses import replace
import unittest
from unittest.mock import patch

from quorune.model import GameConfig, GameState, PlayerState, TurnEntry
from quorune.planar import PlanarSetup
from quorune.rules.planes import Position
from quorune.rules.variant_spec import Variant, resolve_setup
from quorune.variant_setup import Kind, Profile
from tests.test_impl242_33 import DIE, planar
from tests.test_planar_roll import Host, SAMPLE


SEATS = tuple(planar(name) for name in "ABC")


def setup(seats=SEATS, die=DIE, seed=901):
    return resolve_setup(Profile.PLANECHASE, seats, seed, die=die)


class PlanarMaterials(unittest.TestCase):
    def test_third_seat_enables_unrestricted_attacks_even_after_departure(self):
        self.assertFalse(setup(SEATS[:2]).attack_multiple)
        plan = setup()
        self.assertIs(plan.multiplayer.variant, Variant.FREE_FOR_ALL)
        self.assertTrue(plan.attack_multiple)
        self.assertIsNone(plan.range_of_influence)
        for live in (tuple("ABC"), tuple("BC")):
            roster = plan.turn_start(live)
            for actor in live:
                self.assertCountEqual(roster.attack_seats(actor), set(live) - {actor})
        with patch("quorune.variant_setup.Random") as rng:
            with self.assertRaises(ValueError):
                setup(SEATS[:1])
            rng.assert_not_called()

    def test_middle_seat_cannot_borrow_surplus_or_reuse_a_name(self):
        seats = (planar("A", 11), SEATS[1], planar("C", 12))
        before = setup(seats)
        self.assertEqual([len(z.deck) for z in before.command], [11, 10, 12])
        middle = seats[1]
        cards = middle.supplement
        for bad in (
            (), cards[:-1],
            cards + (replace(cards[0], uid="extra", english_name="Third event"),),
            cards[:-1] + (replace(cards[-1], english_name=cards[0].english_name),),
            cards + (replace(cards[-1], uid="extra", english_name="Scheme", kind=Kind.SCHEME),),
        ):
            with self.subTest(deck=bad), patch("quorune.variant_setup.Random") as rng:
                with self.assertRaises(ValueError):
                    setup((seats[0], replace(middle, supplement=bad), seats[2]))
                rng.assert_not_called()
        self.assertEqual(setup(seats), before)

    def test_each_face_is_necessary_before_any_player_is_chosen(self):
        for index, original in enumerate(DIE):
            for face in {"blank", "chaos", "planeswalker"} - {original}:
                bad = DIE[:index] + (face,) + DIE[index + 1:]
                with self.subTest(index=index, face=face), patch("quorune.variant_setup.Random") as rng:
                    with self.assertRaises(ValueError):
                        setup(die=bad)
                    rng.assert_not_called()
        for bad in ((), DIE[:5], DIE + ("blank",), DIE * 2):
            with self.subTest(die=bad), patch("quorune.variant_setup.Random") as rng:
                with self.assertRaises(ValueError):
                    setup(die=bad)
                rng.assert_not_called()
        rotated = DIE[1:] + DIE[:1]
        self.assertEqual(setup(die=rotated).die, rotated)
        self.assertEqual(setup(die=rotated).command, setup().command)

    def test_phenomenon_and_plane_keep_physical_command_membership(self):
        # Pick a replay with a phenomenon immediately below a starting plane.
        for seed in range(128):
            plan = setup(seed=seed)
            first = plan.first
            zone = next(z for z in plan.command if z.owner == first)
            if zone.deck[0].kind is Kind.PLANE and zone.deck[1].kind is Kind.PHENOMENON:
                break
        else:
            self.fail("No mixed opening across 128 seeded shuffles")
        self.assertEqual(plan, setup(seed=seed))
        for viewer in (None, *plan.turn_order):
            projection = repr(plan.view(viewer))
            self.assertNotIn("English", projection)
            self.assertNotIn("-plane-", projection)

        players = {n: PlayerState(n, n, life=20) for n in plan.turn_order}
        for n, player in players.items():
            player.mulligan_status = "kept"
            player.zones["library"] = [f"{n}-ordinary-{i}" for i in range(12)]
        ordinary = deepcopy({n: player.zones for n, player in players.items()})
        state = GameState(
            game_id="mixed", config=GameConfig(format_name="planechase", seed=seed),
            players=players, cards={}, deck_names={}, commander_oracle_ids={},
            turn_order=list(plan.turn_order), current_turn=None, last_normal_turn_player=None,
        )
        table = PlanarSetup.open_table(plan, state)
        state.started = True
        state.current_turn = TurnEntry("one", first)
        state.turn_sequence = 1
        state.active_player = state.priority_player = first
        with patch(SAMPLE, return_value=2):
            pending, host = table.forced(Host(state), first)
        key = host.state.stack[-1].stack_id
        with self.assertRaises(ValueError):
            pending.resolve_walk(host, key + "-stale")
        walked, resolved = pending.resolve_walk(host, key)
        self.assertEqual(walked, pending.resolve_walk(host, key)[0])
        for snapshot, up in ((table, zone.deck[0]), (pending, zone.deck[0]), (walked, zone.deck[1])):
            expected = [
                (card.uid, seat.name, card.kind is Kind.PHENOMENON,
                 Position.FACE_UP if card == up else Position.DECK)
                for seat in SEATS for card in seat.supplement
            ]
            self.assertCountEqual([
                (card.ref.uid, card.owner, card.phenomenon, card.position)
                for card in snapshot.planes.cards
            ], expected)
            for seat in SEATS:
                current = next(z for z in snapshot.plan.command if z.owner == seat.name)
                self.assertCountEqual(current.deck + current.placed, seat.supplement)
                self.assertEqual(current.placed, (up,) if seat.name == first else ())
        for current in (state, host.state, resolved.state):
            self.assertEqual({n: p.zones for n, p in current.players.items()}, ordinary)
