import unittest
from dataclasses import replace

from quorune.errors import GameRuleError
from quorune.schemes import Function, SchemeEngine, SchemeText
from tests.test_schemes import table
from tests.test_vanguard_avatar import enter, open_game


class SchemeRepair(unittest.TestCase):
    def test_policy(self):
        for rumble in (False, True):
            host = table(rumble=rumble)
            plan = host.schemes.plan
            self.assertEqual(plan, table(rumble=rumble).schemes.plan)
            for bad in (replace(plan, life_pools=()), replace(plan, villains=("B",)),
                        replace(plan, teams=(("A", "B"), ("C", "D"))),
                        replace(plan, hand_sizes=())):
                with self.assertRaises(ValueError):
                    SchemeEngine(None, host.state, plan=bad, catalog=host._texts)
            if rumble:
                with self.assertRaises(ValueError):
                    SchemeEngine(None, host.state, plan=replace(plan, decision=None),
                                 catalog=host._texts)

    def test_repair280_schemes_SchemeRepair_projection(self):
        text = SchemeText(True, ((Function.STATIC, "limit"), (Function.ACTIVATED, "life"),
                                 (Function.OTHER_MOTION, "watch")),
                          oracle_id="test-scheme", extra_maximum=2, life_activation="life")
        host = table(text, text)
        host.set_scheme_in_motion("A")
        host.set_scheme_in_motion("A")
        first, second = host.schemes.exposed
        self.assertTrue(host.activation_candidate("A", first.source, "life"))
        self.assertNotIn(first.uid, repr(host.scheme_view()))
        for face in (first, second):
            with self.assertRaises(ValueError), host.transaction():
                host.state.cards[face.source].face_down = True
                host._motion_trigger(first.source, "A", "watch", second.source)
            self.assertFalse(host.state.cards[face.source].face_down)
        with self.assertRaises(ValueError), host.transaction():
            host.state.cards[first.source].ref = first.uid
            host.scheme_abilities(Function.STATIC)
        with self.assertRaises(ValueError), host.transaction():
            card = host.state.cards[first.source]
            card.annotations.clear()
            host._activated_abilities(card)
        self.assertTrue(host.activation_candidate("A", first.source, "life"))

    def test_repair280_schemes_SchemeRepair_upkeep(self):
        game = open_game(abilities=True)
        host = game.host
        enter(host, "A", "beginning", "upkeep")
        host._log(None, "step.begin", "Upkeep")
        other = open_game(abilities=True)
        enter(other.host, "A", "beginning", "upkeep")
        other.host._log(None, "step.begin", "Upkeep")
        other.enter_upkeep()
        with self.assertRaises(GameRuleError):
            game.enter_upkeep(held_triggers=tuple(other.host.state.stack))
        self.assertFalse(host.state.stack)
        game.enter_upkeep()
        self.assertEqual(len(host.state.stack), 1)
