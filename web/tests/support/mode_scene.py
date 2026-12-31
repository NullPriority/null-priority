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


def build_balor_scene(stack):
    """Leave the declaration, all branches and every answer to the signed-in clients."""
    from test_p1_w1_multi_a import BalorNativeTests

    class SessionFixture(BalorNativeTests):
        """The registered card database stays open for this room."""

    SessionFixture.setUpClass()
    stack.callback(SessionFixture.tearDownClass)
    fixture = SessionFixture()
    game = fixture.session(6080203)
    source = fixture.add(game.engine, "Balor", ref="A91")
    source.acquired_control_turn_count = -1
    fixture.add(game.engine, "Sol Ring", seat="B", ref="B91")
    fixture.add(game.engine, "Sol Ring", seat="C", ref="C91")
    fixture.add(game.engine, "Ornithopter", seat="C", ref="C92")
    game.engine.create_token("C", name="Treasure", characteristics={"type_line": "Token Artifact — Treasure"})
    fixture.add(game.engine, "Mountain", seat="D", zone="hand", ref="D91")
    fixture.assert_closed(game, source)
    fixture.prepare(game)
    fixture.checkpoint(game)
    fixture.until(game, lambda current: current.state.pending_decision is not None
                  and current.state.pending_decision.kind == "combat.attackers")
    fixture.assertEqual(["A"], game.state.pending_decision.actors)
    return game
