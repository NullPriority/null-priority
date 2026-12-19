import unittest
from dataclasses import replace

from quorune.errors import GameRuleError
from quorune.maximum_hand_size import effective_maximum_hand_size
from quorune.schemes import Function, SchemeEngine, SchemeText
from quorune.semantic_runtime.values import resolve_semantic_value
from quorune.variant_setup import Profile, Seat, VariantSetup
from tests.test_schemes import main, table
from tests.test_vanguard_avatar import EmptyCatalog


class SchemeRoutes(unittest.TestCase):
    def test_repair288_scheme_SchemeRoutes_registration(self):
        host = table(rumble=True)
        seats = tuple(Seat(z.owner, z.deck) for z in host.schemes.plan.command)
        with self.assertRaises(ValueError):
            VariantSetup.resolve(Profile.VANGUARD, seats, 41)
        with self.assertRaises(ValueError):
            VariantSetup.resolve(Profile.RUMBLE, seats[:-1] + (replace(seats[-1], supplement=seats[0].supplement),), 41)
        starters = set()
        for seed in range(12):
            plan = VariantSetup.resolve(Profile.RUMBLE, seats, seed)
            starters.add(plan.first)
            state = host.state
            state.config = replace(state.config, seed=seed, vanguard_modifiers=None)
            state.turn_order = list(plan.turn_order)
            current = SchemeEngine(host.card_db, state, plan=plan, catalog=host._texts)
            self.assertFalse(current.scheme_view()["shared_turns"])
            self.assertTrue(current.scheme_view()["attack_multiple"])
            for actor in plan.turn_order:
                main(current, actor)
            self.assertEqual(tuple(f.controller for f in current.schemes.exposed), plan.turn_order)
            with self.assertRaises(ValueError):
                state.config = replace(state.config, vanguard_modifiers={"A": 1})
                SchemeEngine(host.card_db, state, plan=plan, catalog=host._texts)
        self.assertGreater(len(starters), 1)

    def test_repair288_scheme_SchemeRoutes_team(self):
        host = table()
        plan = host.schemes.plan
        seats = tuple(Seat(z.owner, z.deck) for z in plan.command)
        plan = VariantSetup.resolve(Profile.ARCHENEMY, seats[1:] + seats[:1], 41, archenemy="A")
        state = host.state
        state.players = {z.owner: state.players[z.owner] for z in plan.command}
        state.turn_order = list(plan.turn_order)
        game = SchemeEngine(host.card_db, state, plan=plan, catalog=host._texts)
        self.assertTrue(game.scheme_view()["shared_turns"])
        self.assertTrue(game.scheme_view()["attack_multiple"])
        with self.assertRaises(ValueError):
            state.config = replace(state.config, giant_teams=dict.fromkeys("ABCD", "one"))
            SchemeEngine(host.card_db, state, plan=plan, catalog=host._texts)

    def test_repair288_scheme_SchemeRoutes_projection(self):
        text = SchemeText(True, ((Function.STATIC, "max"),), oracle_id="private", extra_maximum=2)
        host = table(text, text)
        host.card_db = EmptyCatalog()
        player = host.state.players["A"]
        self.assertEqual(effective_maximum_hand_size(host, "A"), 7)
        for expected in (9, 11):
            host.set_scheme_in_motion("A")
            self.assertEqual(effective_maximum_hand_size(host, "A"), expected)
            self.assertEqual(player.max_hand_size, 7)
        first, second = host.schemes.exposed
        card = host.state.cards[first.source]
        self.assertIs(host.move_card(first.source, "exile"), card)
        self.assertEqual(card.zone, "command")
        with self.assertRaisesRegex(GameRuleError, "Cannot cast a scheme"):
            host._cast("A", {"id": first.source}, authorized_from_zone="command")
        host.abandon_scheme(first.source)
        self.assertEqual(effective_maximum_hand_size(host, "A"), 9)
        with self.assertRaises(ValueError), host.transaction():
            host.state.cards[second.source].face_down = True
            effective_maximum_hand_size(host, "A")
        self.assertEqual(effective_maximum_hand_size(host, "A"), 9)

    def test_repair288_scheme_SchemeRoutes_source(self):
        text = SchemeText(True, ((Function.OTHER_MOTION, "observe"),))
        host = table(text, text)
        plan = host.schemes.plan
        zone, *others = plan.command
        first_card, twin, *rest = zone.deck
        twin = replace(twin, english_name=first_card.english_name)
        zone = replace(zone, deck=(first_card, twin, *rest))
        host = SchemeEngine(host.card_db, host.state, plan=replace(plan, command=(zone, *others)),
                            catalog=host._texts)
        host.set_scheme_in_motion("A")
        host.set_scheme_in_motion("A")
        first, second = host.schemes.exposed
        host._stabilize()
        item, = host.state.stack
        self.assertEqual(resolve_semantic_value(host, "$source", item), first.source)
        host.abandon_scheme(first.source)
        self.assertIsNone(resolve_semantic_value(host, "$source", item))
        self.assertIn(second.source, repr(host.scheme_view()))
