"""Force of Will with both prices available and two private blue payment choices."""


def build_cost_scene(stack):
    from test_fixed_public_alternative_costs import ForceOfWillNativeTests

    class SessionFixture(ForceOfWillNativeTests):
        """Keep the native fixture database open across room reconnects."""

    SessionFixture.setUpClass()
    stack.callback(SessionFixture.tearDownClass)
    scene = SessionFixture()
    game = scene.session(11890716)
    force = scene.add(game.engine, "Force of Will", zone="hand", ref="A91")
    scene.add(game.engine, "Opt", zone="hand", ref="A92")
    scene.add(game.engine, "Opt", zone="hand", ref="A93")
    scene.add(game.engine, "Sol Ring", zone="hand", ref="A94")
    bolt = scene.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref="B91")
    other = scene.add(game.engine, "Lightning Bolt", seat="D", zone="hand", ref="D91")
    scene.assert_closed(game, force)
    scene.assert_closed(game, bolt)
    game.state.players["D"].mana_pool["R"] = 1
    game.state.players["B"].mana_pool["R"] = 1
    game.state.players["A"].mana_pool.update({"C": 3, "U": 2})
    scene.prepare(game, active="B", actor="B")
    scene.checkpoint(game)
    scene.cast_for(game, "B", bolt, ["C"])
    scene.cast_for(game, "D", other, ["B"])
    scene.priority(game, "A")
    return game
