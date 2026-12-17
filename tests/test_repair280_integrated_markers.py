import unittest

from quorune.model import GameState
from quorune.rules.influence_snapshot import InfluenceError, influence_snapshot
from tests import test_repair274_integrated_turn as fixtures


class MarkerTests(unittest.TestCase):
    def test_departure_and_stale_ring(self):
        fixture = fixtures.RuntimeRange()
        host = fixture.start()
        host.state.players["B"].in_game = False
        old = host.state.to_dict()
        host.state = GameState.from_dict(old)
        self.assertFalse(influence_snapshot(host.state).reaches("A", "C"))
        fixture.advance(host)
        new = host.state.to_dict()
        self.assertTrue(influence_snapshot(GameState.from_dict(new)).reaches("A", "C"))
        for fields in ({"influence_seats": old["influence_seats"]},
                       {"influence_seats": old["influence_seats"],
                        "influence_turn_marker": old["influence_turn_marker"]},
                       {"influence_turn_marker": None}, {"turn_sequence": True}):
            with self.assertRaises(InfluenceError):
                GameState.from_dict({**new, **fields})
        host.state.influence_snapshot = GameState.from_dict(old).influence_snapshot
        with self.assertRaises(InfluenceError):
            host.state.to_dict()

    def test_legacy_upgrade(self):
        fixture = fixtures.RuntimeRange()
        host = fixture.start()
        raw = host.state.to_dict()
        raw.pop("influence_turn_marker")
        with self.assertRaises(InfluenceError):
            GameState.from_dict(raw)
        raw.pop("influence_turn_version")
        host.state = GameState.from_dict(raw)
        self.assertNotIn("influence_turn_marker", host.state.to_dict())
        fixture.advance(host)
        self.assertIn("influence_turn_marker", host.state.to_dict())
