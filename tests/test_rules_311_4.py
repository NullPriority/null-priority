import unittest

from quorune.rules.planes import (
    Ability, Chaos, CommandCard, PlanarAbilitySource, PlanarController, PlanarRef,
    PlanarState, Position,
)


class PlaneSources(unittest.TestCase):
    def setUp(self):
        self.up = PlanarRef("visible")
        self.down = PlanarRef("private")
        self.source = PlanarAbilitySource(self.up, "B")
        self.state = PlanarState(PlanarController(("A", "B"), "B"), (
            CommandCard(self.up, "A", False, Position.FACE_UP),
            CommandCard(self.down, "B", False),
        ))

    def test_ordinary_paths_require_face_up(self):
        shown = self.state.transition(self.down, Position.REVEALED_IN_DECK)
        for path in (Ability.STATIC, Ability.TRIGGERED, Ability.ACTIVATED):
            self.assertEqual(self.state.sources(path), (self.source,))
            self.assertEqual(shown.sources(path), (self.source,))
            self.assertEqual(shown.transition(self.up, Position.DECK).sources(path), ())
        self.assertNotIn("private", repr(self.state))
        self.assertNotIn("private", repr(self.state.sources(Ability.TRIGGERED)))
        with self.assertRaises(ValueError):
            shown.sources("activated")

    def test_concealment_invalidates_references_but_reveal_does_not(self):
        shown = self.state.transition(self.down, Position.REVEALED_IN_DECK)
        hidden = shown.transition(self.down, Position.DECK)
        active = hidden.transition(self.down, Position.FACE_UP)
        self.assertEqual(active.sources(Ability.STATIC)[0].ref, self.down)
        concealed = active.transition(self.down, Position.DECK)
        fresh = PlanarRef("private", 1)
        restored = concealed.transition(fresh, Position.FACE_UP)
        before = restored.sources(Ability.TRIGGERED)
        self.assertEqual(before, (PlanarAbilitySource(fresh, "B"), self.source))
        with self.assertRaisesRegex(ValueError, "^Unavailable planar object$"):
            restored.transition(self.down, Position.DECK)
        with self.assertRaisesRegex(ValueError, "^Unavailable planar object$"):
            restored.chaos(Chaos.FOR_OBJECT, self.down)
        self.assertEqual(restored.sources(Ability.TRIGGERED), before)
        self.assertEqual(active.sources(Ability.ACTIVATED)[0].ref, self.down)
        self.assertEqual(active.transition(self.down, Position.DECK), concealed)

    def test_chaos_exception_is_addressed_and_plane_only(self):
        shown = self.state.transition(self.down, Position.REVEALED_IN_DECK)
        for event in (Chaos.SYMBOL_ROLLED, Chaos.INSTRUCTION):
            self.assertEqual(shown.chaos(event), (self.source,))
            with self.assertRaises(ValueError):
                shown.chaos(event, self.down)
        self.assertEqual(shown.chaos(Chaos.FOR_OBJECT, self.up), (self.source,))
        self.assertEqual(self.state.chaos(Chaos.FOR_OBJECT, self.down), ())
        trigger = shown.chaos(Chaos.FOR_OBJECT, self.down)
        self.assertEqual(trigger, (PlanarAbilitySource(self.down, "B"),))
        later = shown.begin_turn("A")
        self.assertEqual(later.chaos(Chaos.FOR_OBJECT, self.down)[0].controller, "A")
        self.assertEqual(trigger[0].controller, "B")
        with self.assertRaises(ValueError):
            shown.chaos(Chaos.FOR_OBJECT)
        phenomenon = PlanarState(shown.control, (
            CommandCard(self.down, "A", True, Position.REVEALED_IN_DECK),
        ))
        self.assertEqual(phenomenon.chaos(Chaos.FOR_OBJECT, self.down), ())
        face_up = phenomenon.transition(self.down, Position.FACE_UP)
        self.assertEqual(face_up.chaos(Chaos.SYMBOL_ROLLED), ())
        self.assertEqual(face_up.chaos(Chaos.FOR_OBJECT, self.down), ())

    def test_ambiguous_or_malformed_identity_fails_closed(self):
        with self.assertRaises(ValueError):
            PlanarState(self.state.control, self.state.cards + (
                CommandCard(PlanarRef("visible", 1), "B", False),
            ))
        for generation in (True, -1, 1.0):
            with self.assertRaises(ValueError):
                PlanarRef("visible", generation)
        with self.assertRaises(ValueError):
            self.state.transition(self.up, Position.REVEALED_IN_DECK)
        self.assertEqual(self.state.chaos(Chaos.INSTRUCTION), (self.source,))

    def test_multiple_planes_do_not_leak_hidden_deck_order(self):
        reversed_state = PlanarState(self.state.control, self.state.cards[::-1])
        self.assertEqual(self.state, reversed_state)
        for original in (self.state, reversed_state):
            shown = original.transition(self.down, Position.FACE_UP)
            self.assertEqual(shown.chaos(Chaos.INSTRUCTION), (
                PlanarAbilitySource(self.down, "B"), self.source,
            ))
            self.assertEqual(shown.chaos(Chaos.FOR_OBJECT, self.up), (self.source,))
