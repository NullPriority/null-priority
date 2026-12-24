"""Start at the engine-issued four-player opening hand declaration."""

from copy import deepcopy

from quorune.model import GameConfig
from quorune.session import CommanderSession
from test_chosen_counter_movement import ChosenCounterMovementTests


def build_mulligan_scene(stack):
    class OpeningFixture(ChosenCounterMovementTests):
        """Use the compact Isamaru and Plains deck without pre-keeping."""

    OpeningFixture.setUpClass()
    stack.callback(OpeningFixture.tearDownClass)
    seed = 103504
    game = CommanderSession.create(
        OpeningFixture.db, {seat: deepcopy(OpeningFixture.deck) for seat in "ABCD"},
        first_player="A", seed=seed,
        # Match the live server opening policy, including bottoming only after keeping.
        config=GameConfig(
            seed=seed, auto_pass_empty_priority=False,
            realistic_mulligan_guard=False, mulligan_bottom_on_keep_version=1,
        ),
    )
    OpeningFixture().assertEqual("mulligan.declare", game.state.pending_decision.kind)
    return game
