"""NP-FX-015: a native private tutor search over distinct, identically named cards."""


def build_overflow_scene(stack, *, count=512):
    from test_ui_search_outcomes import SearchOutcomeTests

    class SessionFixture(SearchOutcomeTests):
        """Keep the fixture database scoped to one live game."""

    SessionFixture.setUpClass()
    stack.callback(SessionFixture.tearDownClass)
    scene = SessionFixture()
    game = scene.session(70123015)
    engine = game.engine
    spell = scene.add(engine, "Demonic Tutor", zone="hand", ref="A91")
    scene.assert_closed(game, spell)
    for oid in tuple(game.state.players["A"].zones["library"]):
        engine.move_card(oid, "graveyard", log=False)
    for index in range(count):
        scene.add(engine, "Wastes", zone="library", ref=f"overflow-choice-{index:04}")
    engine.shuffle_library("A", reason="Prepare a hidden library")
    scene.prepare(game, mana={"B": 1, "C": 1})
    scene.checkpoint(game)
    scene.cast_for(game, "A", spell)
    pending = scene.resolve(game)
    scene.assertEqual(pending.kind, "semantic.search")
    scene.assertEqual(pending.actors, ["A"])
    return game
