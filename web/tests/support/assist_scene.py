"""Bring Down with two legal helpers and two creatures to target."""


def build_assist_scene(stack):
    from test_assist_payment import AssistRuntimeTests

    class SessionFixture(AssistRuntimeTests):
        """Keep the fixture database open through reconnects."""

    SessionFixture.setUpClass()
    stack.callback(SessionFixture.tearDownClass)
    scene = SessionFixture()
    game = scene.session(741109)
    spell = scene.add(game.engine, "Bring Down", zone="hand", ref="A91")
    scene.add(game.engine, "Ancient Brontodon", seat="C", ref="C91")
    scene.add(game.engine, "Ancient Brontodon", seat="D", ref="D91")
    scene.add(game.engine, "Generic Bound Growth", seat="B", zone="hand", ref="B91")
    scene.assert_normal_admission(game, spell)

    game.state.players["B"].mana_pool["U"] = 3
    game.state.players["D"].mana_pool["R"] = 2
    scene.prepare(game, mana={"W": 1, "C": 1})
    scene.checkpoint(game)
    return game
