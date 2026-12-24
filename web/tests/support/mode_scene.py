"""Native Pawprint spell with two legal nonland targets controlled by different seats."""


def build_mode_scene(stack):
    from test_pawprint_modes import BURROW, PawprintModeTests

    class SessionFixture(PawprintModeTests):
        """Keep the temporary database open for this room only."""

    SessionFixture.setUpClass()
    stack.callback(SessionFixture.tearDownClass)
    scene = SessionFixture()
    game = scene.session(75180011)
    source = scene.add(game.engine, BURROW, zone="hand", ref="A91")
    scene.add(game.engine, "Grizzly Bears", seat="B", ref="B91")
    scene.add(game.engine, "Ornithopter", seat="C", ref="C91")
    scene.add(game.engine, "Plains", seat="B", ref="B92")
    scene.assert_closed(game, source)
    scene.prepare(game, mana={"C": 3, "W": 2})
    scene.checkpoint(game)
    scene.option(scene.action(game, "A", source), "mode_2", "mode_2_repeat_2")
    return game
