import unittest
from types import SimpleNamespace

from quorune.planar import PlanarSetup
from quorune.rules.variant_spec import resolve_setup
from quorune.variant_setup import Card, FirstChoice, Kind, Profile, Seat, VariantSetup


class OpeningTests(unittest.TestCase):
    def test_match(self):
        seats = tuple(map(Seat, "ABC"))
        plan = VariantSetup.resolve(Profile.CONSTRUCTED, seats, 7, decision=FirstChoice("A", "B"))
        self.assertEqual(plan.turn_order, tuple("BCA"))
        self.assertEqual(plan.next_choice("A", "C", loser=None), FirstChoice("A", "C", "A"))
        choice = plan.next_choice("C", "A", loser="C")
        replay = VariantSetup.resolve(Profile.CONSTRUCTED, seats[::-1], 9, decision=choice)
        self.assertEqual(replay.turn_order, tuple("ACB"))
        self.assertEqual(replay.decision.previous_loser, "C")
        for invalid in (FirstChoice("B", "C", "A"), FirstChoice("A", "A", "A", "C"),
                        FirstChoice("A", "X"), FirstChoice("X", "B")):
            with self.assertRaises(ValueError):
                VariantSetup.resolve(Profile.CONSTRUCTED, seats, 7, decision=invalid)

    def test_closure273_join_variants_OpeningTests_draft(self):
        power = Card("p", "Power Play", Kind.CONSPIRACY)
        def draft(selected):
            seats = Seat("A"), Seat("B"), Seat("C", sideboard=(power,), selected=selected)
            return VariantSetup.resolve(Profile.CONSPIRACY_DRAFT, seats, 8, decision=FirstChoice("A", "B"))
        self.assertEqual(draft(()).first, "B")
        self.assertNotIn("Power Play", str(draft(()).view("B")))
        plan = draft(("p",))
        self.assertEqual(plan.turn_order, tuple("CAB"))
        self.assertEqual(plan.decision.selected, "B")
        self.assertEqual(plan.hand_sizes, tuple((name, 7) for name in "ABC"))
        self.assertEqual(plan.life_pools, tuple(((name,), 20) for name in "ABC"))
        self.assertFalse(plan.shared_turns)
        self.assertIsNone(plan.range_of_influence)
        self.assertEqual(plan.view("B")["opening_seating"]["attack_seats"], ("A", "C"))
        with self.assertRaises(ValueError):
            draft(("other",))

    def test_archenemy(self):
        deck = tuple(Card(str(i), str(i), Kind.SCHEME, True) for i in range(20))
        seats = Seat("A"), Seat("B", deck), Seat("C")
        for profile in (Profile.ARCHENEMY, Profile.ARCHENEMY_COMMANDER):
            plan = VariantSetup.resolve(profile, seats, 1, archenemy="B", decision=FirstChoice("C", "A"))
            self.assertEqual(plan.turn_groups, (("B",), ("C", "A")))
            self.assertEqual(plan.view()["starting_team"], ("B",))
            self.assertEqual(plan, VariantSetup.resolve(profile, seats, 1, archenemy="B"))
            with self.assertRaises(ValueError):
                plan.next_choice("A", "C", loser=None)

    def test_planes(self):
        seats = tuple(Seat(name, tuple(
            Card(f"{name}-{i}", f"Secret {i}", Kind.PLANE, True) for i in range(10)
        )) for name in "ABC")
        def prepare(profile):
            return resolve_setup(profile, seats, 5, die=("chaos", "planeswalker") + ("blank",) * 4,
                                 decision=FirstChoice("A", "C"))
        plan = prepare(Profile.PLANECHASE)
        self.assertEqual(plan, prepare(Profile.PLANECHASE))
        self.assertEqual(plan.turn_groups, (("C",), ("A",), ("B",)))
        self.assertNotIn("Secret", str(plan.view("C")))
        state = SimpleNamespace(started=False, current_turn=None, pending_decision=None,
                                turn_order=tuple("CAB"), players={
                                    name: SimpleNamespace(mulligan_status="kept") for name in "ABC"})
        opened = PlanarSetup.finish_opening(plan, state)
        before, after = plan.command[2], opened.command[2]
        self.assertEqual(after.placed + after.deck, before.deck)
        self.assertEqual(len(after.placed), 1)
        self.assertEqual(plan.command[:2], opened.command[:2])
        self.assertEqual(opened.decision, plan.decision)
        with self.assertRaises(ValueError):
            PlanarSetup.finish_opening(opened, state)
        with self.assertRaises(ValueError):
            prepare(Profile.COMMANDER)
