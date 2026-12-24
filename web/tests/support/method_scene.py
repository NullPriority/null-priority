"""Printed Flashback from the owner’s graveyard beside an ineligible opposing copy."""


def build_method_scene(stack):
    from test_flashback_rules import GrantedFlashbackRuntimeTests

    class SessionFixture(GrantedFlashbackRuntimeTests):
        """Keep the database open for the lifetime of the room."""

    SessionFixture.setUpClass()
    stack.callback(SessionFixture.tearDownClass)
    scene = SessionFixture()
    game = scene.session(70234017)
    source = scene.add(game.engine, "Think Twice", zone="graveyard", ref="A91")
    scene.add(game.engine, "Think Twice", seat="B", zone="graveyard", ref="B91")
    scene.assert_closed(game, source)
    scene.prepare(game, mana={"C": 2, "U": 1})
    scene.checkpoint(game)
    return game
