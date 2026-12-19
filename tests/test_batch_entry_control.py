import unittest

import test_land_entry_putting_player as land
from inherited_composition_fixture import InheritedNativeFixture
from quorune.record import authoritative_state_hash


class BatchEntryControlTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(land.LandEntryPuttingPlayerTests.setUpClass.__func__)

    def test_batch_control_and_transaction_rollback(self):
        for version, default in ((None, "B"), (1, "B"), (2, "A")):
            with self.subTest(version=version):
                engine = self.session(6021103).engine
                engine.state.battlefield_entry_player_version = version
                ids = [
                    self.add(engine, "Swamp", seat="B", zone="graveyard",
                             ref=f"batch-swamp-{i}").object_id for i in range(3)
                ]
                changes = [(oid, "battlefield") for oid in ids]
                actors = {ids[0]: "A", ids[1]: "A"}
                overrides = {ids[1]: "C"}

                def snapshot():
                    return (
                        authoritative_state_hash(engine.state),
                        [(c.owner, c.controller, c.zone, c.logical_object_id)
                         for c in (engine.state.cards[oid] for oid in ids)],
                        [(seat, tuple(player.zones["graveyard"]), tuple(player.zones["battlefield"]))
                         for seat, player in engine.state.players.items()],
                    )

                before = snapshot()
                with self.assertRaisesRegex(RuntimeError, "^abort after entry$"):
                    with engine.transaction():
                        engine._move_cards_simultaneously(
                            changes, reason="batch control", putting_players=actors,
                            destination_controllers=overrides,
                        )
                        for i, expected in enumerate((default, "C", "B")):
                            card = engine.state.cards[ids[i]]
                            self.assertEqual(("B", expected, "battlefield"),
                                             (card.owner, card.controller, card.zone))
                            self.assertNotEqual(before[1][i][-1], card.logical_object_id)
                            self.assertNotIn(ids[i], engine.state.players["B"].zones["graveyard"])
                            for seat, player in engine.state.players.items():
                                self.assertEqual(int(seat == expected),
                                                 player.zones["battlefield"].count(ids[i]))
                        raise RuntimeError("abort after entry")
                self.assertEqual(before, snapshot())
                self.assertEqual(version, engine.state.battlefield_entry_player_version)


if __name__ == "__main__":
    unittest.main()
