"""Resolve Leonin Warleader's attack up to the independent token destinations."""


def build_map_scene(stack):
    from test_attacking_token_results import AttackingTokenResultNativeTests

    class SessionFixture(AttackingTokenResultNativeTests):
        """Scope the fixture database to this room until server shutdown."""

    SessionFixture.setUpClass()
    stack.callback(SessionFixture.tearDownClass)
    scene = SessionFixture()
    game = scene.session(508400399)
    source = scene.add(game.engine, "Leonin Warleader", zone="hand", ref="A91")
    scene.add(game.engine, "Fervor", ref="A92")
    scene.assert_closed(game, source)
    scene.prepare(game, mana={"C": 2, "W": 2})
    scene.checkpoint(game)
    scene.cast_for(game, "A", source)
    scene.assertIsNone(scene.resolve(game))
    scene.attack(game, [(source, "D")])
    pending = scene.resolve(game)
    scene.assertEqual(pending.kind, "semantic.choice")
    scene.assertEqual(pending.actors, ["A"])
    return game
