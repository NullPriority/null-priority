"""Native replicate trigger after paying for two independent spell copies."""


def build_copy_scene(stack):
    from test_fixed_replicate import FixedReplicateRuntimeTests

    class SessionFixture(FixedReplicateRuntimeTests):
        """Keep each room's temporary fixture database alive until server cleanup."""

    SessionFixture.setUpClass()
    stack.callback(SessionFixture.tearDownClass)
    scene = SessionFixture()
    game = scene.session(70256001)
    source = scene.add(game.engine, "Pyromatics", zone="hand", ref="A91")
    scene.assert_closed(game, source)
    scene.prepare(game, mana={"C": 3, "R": 3})
    scene.checkpoint(game)
    scene.replicated_cast(game, source, 2, ["D"])
    pending = scene.resolve(game)
    if pending.kind != "semantic.storm":
        raise ValueError("Replicate did not issue a copy decision")
    return game
