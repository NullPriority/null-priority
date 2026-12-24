"""Two controllers must each keep one Isamaru before either pair separates."""

from test_legend_state_based_choices import LegendStateBasedChoiceNativeTests


def build_state_scene(stack):
    class StateFixture(LegendStateBasedChoiceNativeTests):
        """Keep the native fixture database scoped to this game."""

    StateFixture.setUpClass()
    stack.callback(StateFixture.tearDownClass)
    fixture = StateFixture()
    game, _, _ = fixture.scene(704500201)
    fixture.assertEqual("state.legend", game.state.pending_decision.kind)
    fixture.assertEqual(["C"], game.state.pending_decision.actors)
    return game
