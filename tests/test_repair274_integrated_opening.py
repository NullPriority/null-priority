import unittest
from dataclasses import replace

from common import load_assets
from quorune.commander import OpponentShuffle
from quorune.engine import CommanderEngine
from quorune.model import GameConfig
from quorune.session import ArchenemyCommanderPreparation, PlanechasePreparation
from quorune.variant_setup import Card, FirstChoice, Kind, Seat
from tests import test_closure273_join_start as fixture
from tests.test_impl242_33 import schemes


class IntegratedOpening(unittest.TestCase):
    def assets(self):
        db, first, second = load_assets()
        self.addCleanup(db.close)
        return db, {"A": first, "B": second, "C": first}

    def test_repair274_integrated_opening_IntegratedOpening_match(self):
        db, decks = self.assets()
        choice = FirstChoice("B", "C", "A", "B")
        def create(d, **kw):
            return CommanderEngine.create(db, decks, config=GameConfig(seed=39), decision=d, **kw).state
        state = create(choice)
        self.assertEqual(state.turn_order, list("CAB"))
        self.assertEqual(FirstChoice(**state.players["B"].stats["first_turn_choice"]), choice)
        self.assertEqual(create(FirstChoice("A", "B", "A")).turn_order, list("BCA"))
        with self.assertRaises(ValueError):
            create(replace(choice, chooser="A"))
        with self.assertRaises(ValueError):
            create(choice, first_player="C")

    def test_library(self):
        db, decks = self.assets()
        def libraries(*ops):
            state = CommanderEngine.create(db, decks, config=GameConfig(seed=31), operations=ops).state
            return {seat: [state.cards[k].ref for k in player.zones["library"]]
                    for seat, player in state.players.items()}
        before = libraries()
        cut = OpponentShuffle("C", "A", 3)
        self.assertEqual(libraries(cut)["B"], before["B"])
        self.assertEqual(libraries(cut)["A"][:-3], before["A"][3:])
        self.assertEqual(libraries(cut), libraries(cut))
        with self.assertRaises(ValueError):
            libraries(cut, cut)
        with self.assertRaises(ValueError):
            libraries(replace(cut, actor="A"))

    def test_scheme(self):
        db, decks = self.assets()
        seats = Seat("A"), Seat("B", schemes("B", commander=True)), Seat("C")
        def prepare(*ops):
            return ArchenemyCommanderPreparation.prepare(
                db, decks, seats, archenemy="B", seed=17, operations=ops,
            ).plan.command[1].deck
        original = prepare()
        self.assertEqual(prepare(OpponentShuffle("C", "B", 3)), original[3:] + original[:3])
        with self.assertRaises(ValueError):
            prepare(OpponentShuffle("A", "C"))

    def test_repair274_integrated_opening_IntegratedOpening_planes(self):
        fixture.StartTests.setUp(self)
        def seat(name):
            return Seat(name, tuple(Card(name+str(i), str(i),
                        Kind.PHENOMENON if i == 0 else Kind.PLANE, True) for i in range(10)))
        seats = seat("A"), seat("B")
        def prepare(items, *ops):
            return PlanechasePreparation.prepare(
                self.db, dict.fromkeys("AB", self.plain), items, seed=4,
                decision=FirstChoice("B", "A"), operations=ops,
                die=("planeswalker", "chaos") + ("blank",) * 4,
            )
        original = prepare(seats).plan.command[0].deck
        prepared = prepare(seats, OpponentShuffle("B", "A", 4))
        self.assertEqual(prepared.plan.command[0].deck, original[4:] + original[:4])
        self.assertNotIn("A0", repr(prepared.plan.view("A")))
        with self.assertRaises(ValueError):
            prepared.finish_opening()
        self.assertIsNone(prepared.state.planar_table)
        for player in prepared.state.players.values():
            player.mulligan_status = "kept"
        table = prepared.finish_opening()
        self.assertIs(table, prepared.state.planar_table)
        zone = table.plan.command[0]
        self.assertIs(zone.placed[0].kind, Kind.PLANE)
        self.assertCountEqual(zone.deck + zone.placed, original)
        with self.assertRaises(ValueError):
            prepared.finish_opening()
        with self.assertRaises(ValueError):
            prepare((Seat("A", seats[1].supplement), seats[1]))
