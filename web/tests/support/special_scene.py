"""Give A priority with precisely enough mana to foretell Alrund's Epiphany."""


def build_special_scene(stack):
    from test_self_exile_return_spells import SelfExileReturnSpellTests

    class SessionFixture(SelfExileReturnSpellTests):
        """Keep the native card database open for the room's lifetime."""

    SessionFixture.setUpClass()
    stack.callback(SessionFixture.tearDownClass)
    scene = SessionFixture()
    game = scene.session(751181)
    source = scene.add(game.engine, "Alrund's Epiphany", zone="hand", ref="A91")
    scene.assertTrue(scene.binding(game, source)["strict_capability_ready"])
    scene.prepare(game, mana={"C": 2})
    scene.checkpoint(game)
    return game
