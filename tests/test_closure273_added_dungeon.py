import unittest
from types import SimpleNamespace as NS

from quorune.deck import _construction_issue
from quorune.dungeon_catalog import DUNGEON_CATALOG, VentureMode
from quorune.dungeon_progress import (
    DungeonJourney, VentureProgressIntent, accept_venture, prepare_venture,
)
from quorune.dungeon_runtime import commit_venture_progress, validate_dungeon_membership
from quorune.errors import GameRuleError, StateInvariantError


class DungeonEntryTests(unittest.TestCase):
    def setUp(self):
        self.players = {p: NS(in_game=True, dungeon_journey=None, zones={"command": []})
                        for p in ("A", "B")}
        self.host = NS(state=NS(players=self.players, cards={}, stack=[]),
                       active_seats=("A", "B"), _stable_runtime_id=lambda kind, value: value)

    def test_outside_until_venture(self):
        validate_dungeon_membership(self.host)
        card = NS(name="Dungeon", faces=[], type_line="Dungeon")
        self.assertIsNotNone(_construction_issue(card))
        card.type_line = "Land"
        self.assertIsNone(_construction_issue(card))
        self.host.state.cards["A:1"] = NS(owner="A", zone="hand", object_kind="dungeon")
        with self.assertRaises(StateInvariantError):
            validate_dungeon_membership(self.host)

    def test_independent_virtual_copies(self):
        for seat, player in self.players.items():
            offer, _ = prepare_venture(seat, DungeonJourney(), VentureMode.ORDINARY)
            room = offer.destinations[0]
            with self.assertRaises(ValueError):
                accept_venture("B" if seat == "A" else "A", offer.journey, offer, room)
            player.dungeon_journey = accept_venture(seat, offer.journey, offer, room)
            oid = seat + ":1"
            player.zones["command"].append(oid)
            self.host.state.cards[oid] = NS(
                object_id=oid, owner=seat, controller=seat,
                object_kind="dungeon", zone="command",
                printed_name=DUNGEON_CATALOG[room.dungeon].source_name.split(" // ", 1)[0],
            )
            validate_dungeon_membership(self.host)
        self.host.state.cards["A:1"].zone = "stack"
        with self.assertRaises(StateInvariantError):
            validate_dungeon_membership(self.host)

    def test_nonventure_cannot_materialize_offer(self):
        journey = DungeonJourney()
        offer, _ = prepare_venture("A", journey, VentureMode.ORDINARY)
        intent = VentureProgressIntent("S1", journey, offer, offer.destinations[0])
        self.host.state.stack.append(NS(ref="S1", controller="A", semantic_key="draw",
                                        context={"currently_resolving": True}))
        self.host.semantics = {"draw": NS(effects=[{"op": "draw"}])}
        with self.assertRaisesRegex(GameRuleError, "matching resolving venture"):
            commit_venture_progress(self.host, intent)
        self.assertFalse(self.host.state.cards)
        self.assertIsNone(self.players["A"].dungeon_journey)
