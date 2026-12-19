import unittest
from types import SimpleNamespace as NS

from quorune.dungeon_catalog import VentureMode
from quorune.dungeon_progress import (
    DUNGEON_VENTURE_FIELD, DungeonJourney, VentureProgressIntent, accept_venture, prepare_venture,
)
from quorune.dungeon_runtime import commit_venture_progress, validate_dungeon_membership
from quorune.errors import GameRuleError, StateInvariantError
from quorune.rules.casting.model import CastProposalError
from quorune.rules.casting.source_placement import revalidate_cast_source
from quorune.zone_transitions import ZoneTransitionOwner


class DungeonBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.player = NS(in_game=True, dungeon_journey=None, zones={"command": [], "library": []})
        self.state = NS(players={"A": self.player}, cards={}, stack=[])
        self.host = NS(state=self.state, active_seats=("A",), _stable_runtime_id=lambda k, v: v)
        from quorune.dungeon_catalog import DUNGEON_CATALOG
        self.offer, _ = prepare_venture("A", DungeonJourney(), VentureMode.ORDINARY)
        self.room = self.offer.destinations[0]
        self.card = NS(object_kind="dungeon", object_id="A:1", zone="command", owner="A",
                       controller="A", is_card_object=False,
                       printed_name=DUNGEON_CATALOG[self.room.dungeon].source_name.split(" // ", 1)[0])

    def test_duplicate_zone(self):
        self.player.dungeon_journey = accept_venture("A", self.offer.journey, self.offer, self.room)
        self.state.cards["A:1"] = self.card
        self.player.zones["command"].append("A:1")
        validate_dungeon_membership(self.host)
        self.player.zones["library"].append("A:1")
        with self.assertRaises(StateInvariantError):
            validate_dungeon_membership(self.host)

    def test_command_only(self):
        self.assertTrue(ZoneTransitionOwner._command_bound(NS(host=self.host), self.card, "hand"))
        self.host._resolve_object = lambda *a, **kw: self.card
        with self.assertRaises(CastProposalError):
            revalidate_cast_source(self.host, NS(origin="command", seat="A", card_ref="D"), None, None)

    def test_injected_option(self):
        effect = {"op": "choose_option", "player": "$controller",
                  DUNGEON_VENTURE_FIELD: {"schema_version": 1, "mode": "ordinary"}}
        self.host.semantics = {"draw": NS(effects=[{"op": "draw"}])}
        self.state.stack.append(NS(ref="S", semantic_key="draw", controller="A",
                                   context={"currently_resolving": True, "cast_option_effects": [effect]}))
        with self.assertRaisesRegex(GameRuleError, "unrelated venture"):
            commit_venture_progress(self.host, VentureProgressIntent("S", DungeonJourney(), self.offer, self.room))
        self.assertFalse(self.state.cards)
        self.assertIsNone(self.player.dungeon_journey)
