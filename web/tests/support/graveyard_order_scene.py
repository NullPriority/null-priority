"""CR 404.3 owner-order collection at the boundary of a native simultaneous move."""

from test_chosen_counter_movement import ChosenCounterMovementTests


def build_graveyard_order_scene(stack):
    class ArrivalFixture(ChosenCounterMovementTests):
        """Use the small native four-seat card database for this scene."""

    ArrivalFixture.setUpClass()
    stack.callback(ArrivalFixture.tearDownClass)
    fixture = ArrivalFixture()
    game = fixture.session(404305)
    engine = game.engine
    cards = [fixture.add(engine, name, seat=seat, zone="hand", ref=f"{seat}-arrival-{i}")
             for seat in ("A", "C") for i, name in enumerate(("Forest", "Grizzly Bears"))]
    # As in Core3Rules404And508Tests, seed only the batch and checkpoint the
    # engine-issued pending request. No transfer occurs until all owners answer.
    fixture.prepare(game)
    engine.permissions.invalidate_current()
    game.state.pending_decision = None
    game.state.priority_player = None
    game.state.priority_passes = []
    engine._move_cards_simultaneously(
        [(card.object_id, "graveyard") for card in cards],
        reason="Simultaneous graveyard arrival", log=True, prompt_graveyard_order=True,
    )
    fixture.assertEqual("graveyard.order", game.state.pending_decision.kind)
    fixture.assertEqual(["A"], game.state.pending_decision.actors)
    fixture.checkpoint(game)
    return game
