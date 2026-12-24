"""Entry control exchange after the original chooser leaves during placement."""


def build_nomination_scene(stack):
    from test_entry_control_exchange import EntryControlExchangeTests

    class SessionFixture(EntryControlExchangeTests):
        """Keep the temporary card database scoped to one live game."""

    SessionFixture.setUpClass()
    stack.callback(SessionFixture.tearDownClass)
    scene = SessionFixture()
    game = scene.session(701120601)
    source = scene.add(game.engine, scene.source)
    entrant = scene.add(game.engine, "Treasure Vault", seat="D", zone="hand")
    left = scene.add(game.engine, "Lotus Field", seat="A", ref="A91")
    right = scene.add(game.engine, "Forest", seat="B", ref="B91")
    for card in (source, entrant, left, right):
        scene.assert_closed(game, card)
    scene.prepare(game, active="D", actor="D")
    scene.checkpoint(game)
    played = game.act("pilot:D", {"action_id": "play-land:" + entrant.ref})
    scene.assertTrue(played.ok, played.summary)
    scene.pending_targets(game, chooser="D", controller="A", expected=[left.ref, right.ref])
    game.engine._eliminate_players(["D"], reason="conceded")
    scene.assertEqual(game.state.pending_decision.kind, "trigger.nominate")
    scene.checkpoint(game)
    return game
