"""Pause an Invasion of Ikoria spell as its controller chooses a protector."""


def build_battle_scene(stack):
    from test_entry_x_zone_search import CARD, EntryXZoneSearchTests

    class SessionFixture(EntryXZoneSearchTests):
        """Retain the room's native card database until shutdown."""

    SessionFixture.setUpClass()
    stack.callback(SessionFixture.tearDownClass)
    scene = SessionFixture()
    game = scene.session(107310201)
    battle = scene.add(game.engine, CARD, zone="hand", ref="A91")
    scene.assert_closed(game, battle)
    scene.prepare(game, mana={"G": 2, "C": 2})
    scene.checkpoint(game)
    cast = game.act("pilot:A", {"action_id": "cast:" + battle.ref, "x": 2, "pay": "auto"})
    scene.assertTrue(cast.ok, cast.summary)
    scene.assertEqual(scene.resolve(game).kind, "battle.enter_protector")
    return game
