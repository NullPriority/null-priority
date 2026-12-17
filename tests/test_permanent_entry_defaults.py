import unittest

import test_land_entry_putting_player as land
from inherited_composition_fixture import InheritedNativeFixture


class PermanentEntryTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(land.LandEntryPuttingPlayerTests.setUpClass.__func__)

    def test_actor_default_and_explicit_override_survive_departure_checks(self):
        for override, expected in ((None, "A"), ("C", "C")):
            with self.subTest(override=override):
                game = self.session(6021102)
                self.assertEqual(2, game.state.battlefield_entry_player_version)
                card = self.add(game.engine, "Swamp", seat="B", zone="hand")
                oid = card.object_id
                before = card.logical_object_id
                entered = game.engine.move_card(
                    oid, "battlefield", putting_player="A", controller=override,
                )
                self.assertEqual(("B", expected), (entered.owner, entered.controller))
                self.assertNotEqual(before, entered.logical_object_id)
                battlefield = game.state.players[expected].zones["battlefield"]
                self.assertIn(oid, battlefield)
                self.assertNotIn(oid, game.state.players["B"].zones["battlefield"])
                identity = entered.logical_object_id
                moved = game.engine.move_card(oid, "graveyard")
                self.assertNotEqual(identity, moved.logical_object_id)
                self.assertNotIn(oid, battlefield)
                self.assertIn(oid, game.state.players["B"].zones["graveyard"])
                self.assertNotIn(oid, game.state.players[expected].zones["graveyard"])


    def test_previous_single_entry_outcomes(self):
        for version in (None, 1):
            with self.subTest(version=version):
                engine = self.session(6021104).engine
                engine.state.battlefield_entry_player_version = version
                for i, override in enumerate((None, "C")):
                    card = self.add(engine, "Swamp", seat="B", zone="hand", ref=f"single-swamp-{i}")
                    entered = engine.move_card(
                        card.object_id, "battlefield", putting_player="A", controller=override,
                    )
                    self.assertEqual(override or "B", entered.controller)

    def test_mixed_batch_preserves_explicit_owner_and_other_destinations(self):
        for version, expected in ((None, "B"), (1, "B"), (2, "A")):
            with self.subTest(version=version):
                engine = self.session(6021105).engine
                engine.state.battlefield_entry_player_version = version
                ids = [
                    self.add(engine, "Swamp", seat="B", zone="hand",
                             ref=f"mixed-swamp-{i}").object_id for i in range(5)
                ]
                self.assertEqual(5, len(set(ids)))
                overrides = {ids[1]: "B", ids[2]: "C"}
                engine._move_cards_simultaneously(
                    [(oid, "battlefield") for oid in ids[:4]] + [(ids[4], "graveyard")],
                    reason="mixed destinations",
                    destination_controllers=overrides,
                    putting_players=dict.fromkeys(ids[:3], "A"),
                )
                self.assertEqual({ids[1]: "B", ids[2]: "C"}, overrides)
                for oid, seat in zip(ids[:4], (expected, "B", "C", "B"), strict=True):
                    card = engine.state.cards[oid]
                    self.assertEqual(("B", seat, "battlefield"), (card.owner, card.controller, card.zone))
                    for player, state in engine.state.players.items():
                        self.assertEqual(int(player == seat), state.zones["battlefield"].count(oid))
                self.assertIn(ids[4], engine.state.players["B"].zones["graveyard"])


if __name__ == "__main__":
    unittest.main()
