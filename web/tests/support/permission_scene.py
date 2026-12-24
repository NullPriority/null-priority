"""Temporary play permissions issued by the native fixed impulse effect."""


def build_permission_scene(stack):
    from quorune.record import checkpoint_envelope
    from test_fixed_impulse_access import FixedImpulseAccessRuntimeTests

    class SessionFixture(FixedImpulseAccessRuntimeTests):
        """Keep each game's fixture database alive through the browser session."""

    SessionFixture.setUpClass()
    stack.callback(SessionFixture.tearDownClass)
    scene = SessionFixture()
    game = scene.session(7202503, players=4)
    engine = game.engine
    scene.add_card(engine, seat="A", name="Island", ref="A91", zone="library")
    scene.add_card(engine, seat="A", name="Panharmonicon", ref="A92", zone="library")
    scene.cast_fixed_impulse_spark(engine, ref="A93")
    scene.resolve_top(engine)
    scene.issue_main_priority(engine)
    game.initial_checkpoint = checkpoint_envelope(engine.state)
    game.commands.clear()
    game.decisions.clear()
    return game
