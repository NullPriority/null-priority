"""Native designation scenes. Stop before the witness command, never assign the holder."""

from test_dungeon_progress import DungeonVentureNativeTests
from test_monarch_transition_sacrifice import MonarchTransitionSacrificeTests


def build_designation_scene(name, stack):
    kind = MonarchTransitionSacrificeTests if name == "monarch" else DungeonVentureNativeTests
    # A separate temporary fixture database must stay open for each live game.
    class SessionFixture(kind):
        pass

    SessionFixture.setUpClass()
    stack.callback(SessionFixture.tearDownClass)
    fixture = SessionFixture()
    if name == "monarch":
        game = fixture.session(76281202)
        source = fixture.add(game.engine, "Palace Sentinels", zone="hand")
        fixture.start(game, source, mana={"W": 1, "C": 3})
        fixture.cast(game, "A", source)
    else:
        game = fixture.session(726001)
        source = fixture.add(game.engine, "Aarakocra Sneak", zone="hand")
        fixture.assert_closed(game, source)
        if name == "dungeon":
            explorer = fixture.add(game.engine, "Underdark Explorer", zone="hand")
            fixture.assert_closed(game, explorer)
        fixture.prepare(game, mana={"C": 7, "U": 1, "B": 1})
        fixture.checkpoint(game)
        fixture.cast_for(game, "A", source)
        if name == "dungeon":
            fixture.assertEqual("semantic.search", fixture.resolve(game).kind)
            fixture._choose(game, cards=[])
            fixture.assertIsNone(fixture.resolve(game))
            fixture.cast_for(game, "A", explorer)
            fixture.assertEqual("semantic.choice", fixture.resolve(game).kind)
            fixture.assertEqual(("undercity:1", "undercity:2"), fixture._room_options(game))
            return game

    fixture.resolve_top(game)
    trigger, = game.state.stack
    fixture.assertEqual(source.object_id, trigger.source_object_id)
    for _ in range(3):
        result = game.act(game.pending_principals()[0], {"action_id": "pass"})
        fixture.assertTrue(result.ok, result.summary)
    fixture.assertIsNone(game.state.monarch)
    fixture.assertIsNone(game.state.initiative)
    return game
