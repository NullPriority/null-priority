"""Native CR 903.9a commander choice after a graveyard move."""

from test_chosen_counter_movement import ChosenCounterMovementTests


def build_commander_scene(stack):
    class CommanderFixture(ChosenCounterMovementTests):
        """Isolate the four-seat database for the lifetime of this game."""

    CommanderFixture.setUpClass()
    stack.callback(CommanderFixture.tearDownClass)
    fixture = CommanderFixture()
    game = fixture.session(903901)
    engine = game.engine
    commander = next(card for card in game.state.cards.values() if card.owner == "A" and card.is_commander)
    engine._move_cards_simultaneously(
        [(commander.object_id, "graveyard")], reason="Commander arrival", log=True,
    )
    fixture.prepare(game)
    fixture.assertEqual("state.commander_zone", game.state.pending_decision.kind)
    fixture.assertEqual(["A"], game.state.pending_decision.actors)
    fixture.checkpoint(game)
    return game
