"""Four-player cascade paused at the native offer to cast Sol Ring from exile."""


def build_resolution_scene(stack):
    from quorune.record import checkpoint_envelope
    from test_cascade_rules import CascadeRuntimeTests

    class SessionFixture(CascadeRuntimeTests):
        """Keep the fixture database scoped to this room."""

    SessionFixture.setUpClass()
    stack.callback(SessionFixture.tearDownClass)
    scene = SessionFixture()
    game = scene.session(7028507, players=4)
    scene.prepare_cast_choice(game)
    game.initial_checkpoint = checkpoint_envelope(game.engine.state)
    game.commands.clear()
    game.decisions.clear()
    return game
