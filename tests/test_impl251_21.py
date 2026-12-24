import unittest

from quorune.rules.planes import (
    Ability, Chaos, CommandCard, PlanarAbility, PlanarAbilitySource,
    PlanarController, PlanarGrant, PlanarRef, PlanarState, Position,
)
from quorune.variant_setup import Card, Kind, Profile, Seat, VariantSetup


class PlanarDispatch(unittest.TestCase):
    def setUp(self):
        self.static = PlanarAbility("anthem", Ability.STATIC)
        self.event = PlanarAbility("upkeep", Ability.TRIGGERED)
        self.first = PlanarAbility("pay", Ability.ACTIVATED)
        self.second = PlanarAbility("discard", Ability.ACTIVATED)
        self.slots = (self.static, self.first, self.event, self.second)
        self.visible = PlanarRef("plane")
        self.hidden = PlanarRef("secret")
        self.state = PlanarState(PlanarController(tuple("ABCD"), "A"), (
            CommandCard(self.visible, "D", False, Position.FACE_UP, self.slots),
            CommandCard(self.hidden, "C", False, printed=self.slots),
        ))

    def test_opening_binds_complete_catalog_to_physical_cards(self):
        seats = tuple(Seat(name, tuple(
            Card(f"{name}-{i}", f"Plane {i}", Kind.PLANE, nontraditional=True)
            for i in range(10)
        )) for name in "AB")
        plan = VariantSetup.resolve(
            Profile.PLANECHASE, seats, 431, die=("chaos", "planeswalker") + ("blank",) * 4,
        )
        zone = next(z for z in plan.command if z.owner == plan.first)
        plan = plan.with_zone(zone.reveal_after(0))
        uid = zone.deck[0].uid
        slots = {card.uid: () for seat in seats for card in seat.supplement}
        slots[uid] = self.slots
        state = PlanarState.from_opening(plan, printed=slots)
        source = PlanarAbilitySource(PlanarRef(uid), plan.first)
        self.assertEqual(state.grants(Ability.STATIC), (PlanarGrant(source, self.static),))
        self.assertEqual(state.grants(Ability.TRIGGERED), (PlanarGrant(source, self.event),))
        self.assertEqual(state.grants(Ability.ACTIVATED), (
            PlanarGrant(source, self.first), PlanarGrant(source, self.second),
        ))
        self.assertNotIn(zone.deck[1].uid, repr(state))
        with self.assertRaises(ValueError):
            PlanarState.from_opening(plan, printed={**slots, "foreign": ()})
        with self.assertRaises(ValueError):
            PlanarState.from_opening(plan, printed={**slots, uid: None})
        del slots[zone.deck[1].uid]
        with self.assertRaises(ValueError):
            PlanarState.from_opening(plan, printed=slots)
        with self.assertRaises(ValueError):
            PlanarState.from_opening(plan).grants(Ability.STATIC)
        slots.clear()
        self.assertEqual(state.activation(source, "pay"), PlanarGrant(source, self.first))

    def test_revealed_exception_dispatches_only_addressed_chaos(self):
        shown = self.state.transition(self.hidden, Position.REVEALED_IN_DECK)
        for path in Ability:
            self.assertEqual(shown.grants(path), self.state.grants(path))
            self.assertNotIn("secret", repr(shown.grants(path)))
        with self.assertRaises(ValueError):
            shown.activation(PlanarAbilitySource(self.hidden, "A"), "pay")
        for event in (Chaos.SYMBOL_ROLLED, Chaos.INSTRUCTION):
            grants = shown.chaos_triggers(event)
            self.assertEqual(len(grants), 1)
            self.assertEqual(grants[0].source, PlanarAbilitySource(self.visible, "A"))
            self.assertEqual(grants[0].ability, PlanarAbility("311.7", Ability.TRIGGERED))
            self.assertEqual(shown.chaos(event), (grants[0].source,))
        addressed = shown.chaos_triggers(Chaos.FOR_OBJECT, self.hidden)
        self.assertEqual(len(addressed), 1)
        self.assertEqual(addressed[0].source, PlanarAbilitySource(self.hidden, "A"))
        self.assertEqual(addressed[0].ability, grants[0].ability)
        self.assertEqual(shown.transition(self.hidden, Position.DECK), self.state)
        self.assertEqual(self.state.chaos_triggers(Chaos.FOR_OBJECT, self.hidden), ())

    def test_old_choices_expire_and_printed_slots_survive_concealment(self):
        old = self.state.activation(PlanarAbilitySource(self.visible, "A"), "discard")
        hidden = self.state.transition(self.visible, Position.DECK)
        for path in Ability:
            self.assertEqual(hidden.grants(path), ())
        fresh = PlanarRef("plane", 1)
        for ref in (self.visible, fresh):
            with self.assertRaises(ValueError):
                hidden.activation(PlanarAbilitySource(ref, "A"), "discard")
        restored = hidden.transition(fresh, Position.FACE_UP)
        with self.assertRaises(ValueError):
            restored.activation(old.source, "discard")
        with self.assertRaises(ValueError):
            restored.chaos_triggers(Chaos.FOR_OBJECT, self.visible)
        for key in ("anthem", "upkeep", "311.7", "", None):
            with self.assertRaises(ValueError):
                restored.activation(PlanarAbilitySource(fresh, "A"), key)
        new = restored.activation(PlanarAbilitySource(fresh, "A"), "discard")
        self.assertEqual(new.source, PlanarAbilitySource(fresh, "A"))
        self.assertEqual(new.ability, old.ability)
        self.assertEqual(self.state.activation(old.source, "discard"), old)
        replay = self.state.transition(self.visible, Position.DECK).transition(fresh, Position.FACE_UP)
        self.assertEqual(replay, restored)

    def test_departure_rebinds_both_kinds_without_rewriting_captured_triggers(self):
        ref = PlanarRef("phenomenon")
        phenomenon = CommandCard(ref, "C", True, Position.FACE_UP, (self.event,))
        state = PlanarState(self.state.control, self.state.cards + (phenomenon,))
        captured = state.chaos_triggers(Chaos.INSTRUCTION)
        inherited = state.before_departure(("A", "B"))
        self.assertEqual(inherited, state.before_departure(("B", "A")))
        for snapshot, controller in ((inherited, "C"), (inherited.begin_turn("D"), "D")):
            self.assertEqual(snapshot.grants(Ability.TRIGGERED), (
                PlanarGrant(PlanarAbilitySource(ref, controller), self.event),
                PlanarGrant(PlanarAbilitySource(self.visible, controller), self.event),
            ))
            with self.assertRaises(ValueError):
                snapshot.activation(captured[0].source, "pay")
            offer = PlanarAbilitySource(self.visible, controller)
            self.assertEqual(snapshot.activation(offer, "pay"), PlanarGrant(offer, self.first))
            self.assertEqual(snapshot.chaos(Chaos.INSTRUCTION), (
                PlanarAbilitySource(self.visible, controller),
            ))
        self.assertEqual(captured[0].source.controller, "A")
        with self.assertRaises(ValueError):
            inherited.before_departure(("C", "C"))
        self.assertEqual(inherited.control.seat, "C")

    def test_shared_slot_keys_remain_bound_to_their_own_incarnation(self):
        exposed = self.state.transition(self.hidden, Position.FACE_UP)
        both = tuple(PlanarAbilitySource(ref, "A") for ref in (self.visible, self.hidden))
        self.assertEqual(exposed.grants(Ability.ACTIVATED), tuple(
            PlanarGrant(source, slot) for source in both for slot in (self.first, self.second)
        ))
        reordered = PlanarState(exposed.control, exposed.cards[::-1])
        self.assertEqual(exposed.grants(Ability.ACTIVATED), reordered.grants(Ability.ACTIVATED))
        self.assertEqual(tuple(g.source for g in exposed.chaos_triggers(Chaos.INSTRUCTION)), both)
        self.assertEqual(tuple(
            g.source for g in exposed.chaos_triggers(Chaos.FOR_OBJECT, self.hidden)
        ), both[1:])
        single = exposed.transition(self.visible, Position.DECK)
        with self.assertRaises(ValueError):
            single.activation(both[0], "pay")
        self.assertEqual(single.activation(both[1], "pay"), PlanarGrant(both[1], self.first))

    def test_reject_ambiguous_bindings_and_untyped_paths(self):
        with self.assertRaises(ValueError):
            PlanarAbility("pay", "activated")
        for slots in (
            [self.first], (self.first, PlanarAbility("pay", Ability.STATIC)),
            (PlanarAbility("311.7", Ability.ACTIVATED),), ("unknown",),
        ):
            with self.assertRaises(ValueError):
                CommandCard(self.visible, "D", False, Position.FACE_UP, slots)
        with self.assertRaises(ValueError):
            self.state.grants("static")

    def test_walk_replay_carries_slots_and_chaos_at_the_right_generation(self):
        # A251/work03 owns the roll and ordered command decks. Keep a full
        # private catalog through a complete deck cycle and a turn change.
        from types import SimpleNamespace
        from unittest.mock import patch

        from quorune.model import GameConfig, GameState, PlayerState, TurnEntry
        from quorune.planar import PlanarSetup, PlanarTable

        seats = tuple(Seat(name, tuple(
            Card(f"{name}-{i}", f"Plane {i}", Kind.PLANE, nontraditional=True)
            for i in range(10)
        )) for name in "ABC")
        plan = VariantSetup.resolve(
            Profile.PLANECHASE, seats, 91, die=("chaos", "planeswalker") + ("blank",) * 4,
        )
        a, b, c = plan.turn_order
        game = GameState(
            game_id="planar", config=GameConfig(format_name="planechase", seed=91),
            players={name: PlayerState(name, name, life=20) for name in plan.turn_order},
            cards={}, deck_names={}, commander_oracle_ids={},
            turn_order=list(plan.turn_order), current_turn=None, last_normal_turn_player=None,
        )
        for player in game.players.values():
            player.mulligan_status = "kept"
        opened = PlanarSetup.finish_opening(plan, game)
        slots = {card.uid: self.slots for seat in seats for card in seat.supplement}
        planes = PlanarState.from_opening(opened, printed=slots)
        table = PlanarTable(opened, planes, game.game_id, game.config.seed, opening=(opened, planes))
        game.started = True
        game.turn_sequence = 1
        game.current_turn = TurnEntry("one", a)
        game.active_player = a
        host = SimpleNamespace(state=game)
        original = next(zone for zone in opened.command if zone.owner == a)
        old = PlanarAbilitySource(PlanarRef(original.placed[0].uid), a)
        self.assertEqual(table.planes.activation(old, "pay"), PlanarGrant(old, self.first))

        def cycle(current, staged):
            with patch("quorune.rules.die_roll_occurrence.roll_fixed_die", return_value=2):
                for card in original.deck + original.placed:
                    rolling, pending = current.forced(staged, a)
                    trigger = rolling.events[-1].trigger_id
                    with self.assertRaises(ValueError):
                        rolling.resolve_walk(pending, "wrong")
                    self.assertEqual(len(pending.state.stack), 1)
                    current, staged = rolling.resolve_walk(pending, trigger)
                    self.assertFalse(staged.state.stack)
                    grants = current.planes.grants(Ability.STATIC)
                    self.assertEqual(len(grants), 1)
                    self.assertEqual(grants[0].source.ref.uid, card.uid)
                    with self.assertRaises(ValueError):
                        current.planes.activation(old, "pay")
            return current, staged

        walked, resolved = cycle(table, host)
        self.assertEqual(cycle(table, host)[0], walked)
        self.assertEqual(walked.plan, opened)
        fresh = PlanarRef(old.ref.uid, 1)
        expected_ts = resolved.state.timestamp_sequence
        self.assertEqual(walked.planes.grants(Ability.TRIGGERED), (
            PlanarGrant(PlanarAbilitySource(fresh, a, timestamp=expected_ts), self.event),
        ))
        with self.assertRaises(ValueError):
            walked.planes.chaos_triggers(Chaos.FOR_OBJECT, old.ref)
        resolved.state.current_turn = TurnEntry("two", b)
        resolved.state.turn_sequence += 1
        resolved.state.active_player = b
        with patch("quorune.rules.die_roll_occurrence.roll_fixed_die", return_value=1):
            rolled, _ = walked.forced(resolved, c)
        expected = PlanarAbilitySource(fresh, b, timestamp=expected_ts)
        self.assertEqual(rolled.events[-1].chaos, (expected,))
        self.assertEqual(rolled.planes.activation(expected, "pay"), PlanarGrant(expected, self.first))
        self.assertEqual(table.planes.chaos(Chaos.INSTRUCTION), (old,))
        self.assertFalse(game.stack)
        self.assertNotIn(original.deck[0].uid, repr(rolled))
