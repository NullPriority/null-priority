"""Two independently affordable halves of a native split spell."""


def build_faces_scene(stack):
    from test_aftermath_rules import AftermathRuntimeTests

    class SessionFixture(AftermathRuntimeTests):
        """Keep the split-card database alive for this room."""

    SessionFixture.setUpClass()
    stack.callback(SessionFixture.tearDownClass)
    scene = SessionFixture()
    game = scene.session(320001)
    source = scene.add(game.engine, "Generic Split Draw", zone="hand", ref="A91")
    scene.ready(game, source, {"W": 1, "U": 1, "C": 3})
    scene.checkpoint(game)
    return game
