import unittest
from dataclasses import replace
from unittest.mock import patch

from quorune.command_sources import Ability, CommandSource
from quorune.errors import GameRuleError
from quorune.rules.planes import CommandCard, PlanarRef, Position
from quorune.variant_setup import Card, FirstChoice, Kind, Profile, Seat, VariantSetup
from tests.test_vanguard_avatar import open_game


class CommandBindings(unittest.TestCase):
    def test_avatar_binding(self):
        table = open_game(abilities=True)
        state = table.state
        state.active_player = "A"
        zone = next(z for z in table.plan.command if z.owner == "B")
        self.assertEqual(zone.controller("vB"), "B")
        self.assertIsNone(zone.source("sideB"))
        for path in Ability:
            self.assertEqual(table._avatar("B", path)[0].controller, "B")
            with patch.object(CommandSource, "permits", return_value=False) as gate:
                with self.assertRaises(GameRuleError):
                    table._avatar("B", path)
                gate.assert_called_once_with(path)
        with self.assertRaises(GameRuleError):
            with table.transaction():
                table.state.cards["vB"].zone = "outside"
        self.assertEqual(table._avatar("B")[0].zone, "command")

    def test_signed_totals(self):
        table = open_game()
        for seat, hand, life in (("A", 9, 23), ("B", 6, 18), ("C", 6, 18)):
            player = table.state.players[seat]
            self.assertEqual((len(player.zones["hand"]), player.max_hand_size, player.life),
                             (hand, hand, life))
        seats = tuple(Seat(s, (Card(s, s, Kind.VANGUARD, True,
                                    life_modifier=-3 if s == "A" else 0),)) for s in "AB")
        plan = VariantSetup.resolve(Profile.VANGUARD, seats, 2)
        self.assertEqual(plan.hand_sizes, (("A", 7), ("B", 7)))
        self.assertEqual(plan.life_pools, ((("A",), 17), (("B",), 20)))

    def test_scheme_motion(self):
        seats = tuple(Seat(s, tuple(Card(s + str(i), str(i // 2), Kind.SCHEME, True)
                                    for i in range(20))) for s in "AB")
        plan = VariantSetup.resolve(Profile.RUMBLE, seats, 7, decision=FirstChoice("A", "A"))
        zone = plan.command[1]
        top = zone.deck[0]
        self.assertIsNone(zone.controller(top.uid))
        self.assertFalse(any(zone.source(top.uid).permits(path) for path in Ability))
        after, card = plan.set_top_scheme_in_motion("B")
        self.assertIs(card, top)
        revealed = after.command[1]
        self.assertEqual(revealed.controller(top.uid), "B")
        self.assertTrue(all(revealed.source(top.uid).permits(path) for path in Ability))
        twin = next(c for c in revealed.deck if c.name_key == top.name_key)
        self.assertFalse(revealed.source(twin.uid).permits(Ability.ACTIVATED))
        self.assertEqual(plan.set_top_scheme_in_motion("B"), (after, top))
        with self.assertRaises(ValueError):
            replace(zone, placed=(top,)).reveal_after(0)

    def test_concealed_placement(self):
        card = Card("p", "Power Play", Kind.CONSPIRACY, hidden_agenda=True)
        side = replace(card, uid="q")
        seats = (Seat("A"), Seat("B", sideboard=(card, side), selected=("p",)), Seat("C"))
        plan = VariantSetup.resolve(Profile.CONSPIRACY_DRAFT, seats, 1, decision=FirstChoice("A", "A"))
        self.assertEqual(plan.first, "A")
        zone = plan.command[1]
        self.assertEqual(zone.controller("p"), "B")
        self.assertIsNone(zone.source("q"))
        self.assertEqual(zone.view("B")["placed"], ("Power Play",))
        for viewer in (None, "A", "C"):
            self.assertNotIn("Power Play", repr(plan.view(viewer)))
        with self.assertRaises(ValueError):
            replace(zone, deck=(side,)).reveal_after(0)
        exposed = replace(card, hidden_agenda=False)
        seats = (Seat("A"), Seat("B", sideboard=(exposed,), selected=("p",)), Seat("C"))
        self.assertEqual(VariantSetup.resolve(Profile.CONSPIRACY_DRAFT, seats, 1,
                         decision=FirstChoice("A", "A")).first, "B")

    def test_repair274_command_CommandBindings_phenomenon(self):
        seats = tuple(Seat(s, tuple(Card(s + str(i), str(i),
                                         Kind.PLANE if i else Kind.PHENOMENON, True)
                                    for i in range(10))) for s in "AB")
        die = ("blank",) * 4 + ("chaos", "planeswalker")
        plan = VariantSetup.resolve(Profile.PLANECHASE, seats, 2, die=die)
        with self.assertRaises(ValueError):
            VariantSetup.resolve(Profile.COMMANDER, seats, 2)
        zone = plan.command[0]
        card = next(c for c in zone.deck if c.kind is Kind.PHENOMENON)
        shown = zone.reveal_after(zone.deck.index(card))
        self.assertEqual(zone.source(card.uid).zone, "command")
        self.assertEqual(shown.source(card.uid).zone, "command")
        self.assertTrue(zone.source(card.uid).face_down)
        self.assertFalse(shown.source(card.uid).face_down)
        original = CommandCard(PlanarRef(card.uid), "A", True)
        peek = original.transition(Position.REVEALED_IN_DECK)
        self.assertEqual(peek.transition(Position.DECK).ref, original.ref)
        up = peek.transition(Position.FACE_UP)
        self.assertEqual(up.ref, original.ref)
        self.assertEqual(up.transition(Position.DECK).ref, PlanarRef(card.uid, 1))
