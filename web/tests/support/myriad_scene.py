"""A native Blade of Selves trigger with a planeswalker on each eligible board."""


def build_myriad_scene(stack):
    from test_equipped_myriad import EquippedMyriadTests

    class SessionFixture(EquippedMyriadTests):
        """Keep the temporary card database scoped to this room."""

    SessionFixture.setUpClass()
    stack.callback(SessionFixture.tearDownClass)
    scene = SessionFixture()
    game = scene.session(70211622)
    blade = scene.add(game.engine, "Blade of Selves", zone="hand", ref="A91")
    bearer = scene.add(game.engine, "Grizzly Bears", ref="A92")
    bearer.acquired_control_turn_count = -1
    for seat in ("C", "D"):
        game.engine.create_token(
            seat, name=f"Seat {seat} guardian",
            characteristics={"type_line": "Token Planeswalker — Test", "loyalty": "5"},
        )
    scene.assert_closed(game, blade)
    scene.assert_closed(game, bearer)
    scene.prepare(game, mana={"C": 6})
    scene.checkpoint(game)
    scene.cast(game, "A", blade)
    scene.resolve_top(game)
    scene.equip(game, game.state.cards[blade.object_id], bearer)
    scene.attack(game, [(bearer, "B")])
    pending = scene.resolve(game)
    scene.assertEqual(pending.kind, "semantic.choice")
    scene.assertEqual(pending.actors, ["A"])
    return game
