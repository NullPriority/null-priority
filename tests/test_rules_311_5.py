import unittest

from quorune.rules.planes import (
    Ability, Chaos, CommandCard, PlanarAbilitySource, PlanarController, PlanarRef,
    PlanarState, Position,
)


class PlanarSuccession(unittest.TestCase):
    def setUp(self):
        self.plane = PlanarRef("plane")
        self.event = PlanarRef("phenomenon")
        self.state = PlanarState(PlanarController(tuple("ABCD"), "A"), (
            CommandCard(self.plane, "D", False, Position.FACE_UP),
            CommandCard(self.event, "C", True, Position.FACE_UP),
            CommandCard(PlanarRef("secret"), "A", False),
        ))

    def test_shared_successor_until_next_active_player(self):
        def expected(seat):
            return tuple(PlanarAbilitySource(ref, seat) for ref in (self.event, self.plane))

        self.assertEqual(self.state.sources(Ability.TRIGGERED), expected("A"))
        inherited = self.state.before_departure(("A", "B"))
        self.assertEqual(inherited.control.order, ("C", "D"))
        self.assertEqual(inherited.sources(Ability.TRIGGERED), expected("C"))
        self.assertEqual(inherited.chaos(Chaos.INSTRUCTION), expected("C")[1:])
        self.assertEqual(inherited, self.state.before_departure(("B", "A")))
        self.assertEqual(inherited.begin_turn("D").sources(Ability.STATIC), expected("D"))
        self.assertEqual(inherited.sources(Ability.STATIC), expected("C"))
        with self.assertRaises(ValueError):
            inherited.begin_turn("A")
        with self.assertRaises(ValueError):
            inherited.transition(PlanarRef("secret"), Position.FACE_UP)

    def test_successive_departures_and_wraparound(self):
        state = self.state.begin_turn("D").before_departure(("A", "D"))
        self.assertEqual(state.control.seat, "B")
        self.assertEqual(state.sources(Ability.TRIGGERED), (PlanarAbilitySource(self.event, "B"),))
        self.assertEqual(state.chaos(Chaos.INSTRUCTION), ())
        final = state.before_departure(("B",))
        self.assertEqual(final.control.seat, "C")
        self.assertEqual(final, self.state.begin_turn("D").before_departure(("B", "D", "A")))
        ended = final.before_departure(("C",))
        self.assertIsNone(ended.control.seat)
        self.assertEqual(ended.sources(Ability.STATIC), ())
        with self.assertRaises(ValueError):
            ended.begin_turn("C")

    def test_noncontroller_departure_preserves_designation(self):
        state = self.state.before_departure(("A",))
        self.assertEqual(state.control.seat, "B")
        after = state.before_departure(("C",))
        self.assertEqual(after.control, PlanarController(("B", "D"), "B"))
        with self.assertRaises(ValueError):
            after.before_departure(("B", "A"))
        self.assertEqual(after.chaos(Chaos.SYMBOL_ROLLED), (PlanarAbilitySource(self.plane, "B"),))

    def test_opening_plan_to_trigger(self):
        # Requires the A242 setup owner. Resolve a real private shuffled plan.
        from quorune.planar import PlanarSetup
        from quorune.variant_setup import Card, Kind, Profile, Seat, VariantSetup
        from quorune.model import GameConfig, GameState, PlayerState

        seats = tuple(Seat(name, tuple(
            Card(f"{name}-{i}", f"Plane {i}", Kind.PLANE, nontraditional=True)
            for i in range(10)
        )) for name in "ABCD")
        die = ("chaos", "planeswalker") + ("blank",) * 4
        plan = VariantSetup.resolve(Profile.PLANECHASE, seats, 162, die=die)
        with self.assertRaises(ValueError):
            PlanarState.from_opening(plan)
        state = GameState(
            game_id="test", config=GameConfig(format_name="planechase", seed=162),
            players={n: PlayerState(n, n, life=20) for n in plan.turn_order},
            cards={}, deck_names={}, commander_oracle_ids={},
            turn_order=list(plan.turn_order), current_turn=None, last_normal_turn_player=None,
        )
        for player in state.players.values():
            player.mulligan_status = "kept"
        first = next(z for z in plan.command if z.owner == plan.first)
        expected = PlanarRef(first.deck[0].uid)
        opened = PlanarSetup.finish_opening(plan, state)
        runtime = PlanarState.from_opening(opened)
        self.assertEqual(runtime.control.order, plan.turn_order)
        self.assertEqual(runtime.chaos(Chaos.INSTRUCTION), (PlanarAbilitySource(expected, plan.first),))
        self.assertNotIn(first.deck[1].uid, repr(runtime))
        self.assertEqual(runtime, PlanarState.from_opening(PlanarSetup.finish_opening(plan, state)))
