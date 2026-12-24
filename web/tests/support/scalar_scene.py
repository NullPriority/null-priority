"""Stop admitted, replayable games immediately before scalar answers."""

from test_mana_contribution_draw import ManaContributionDrawNativeTests
from test_opponent_event_fixed_mana_payment import OpponentEventFixedManaPaymentTests


def build_scalar_scene(stack, name):
    base = {"integer": ManaContributionDrawNativeTests, "boolean": OpponentEventFixedManaPaymentTests}[name]

    class ScalarFixture(base):
        """Keep each scene's native database independent until server shutdown."""

    ScalarFixture.setUpClass()
    stack.callback(ScalarFixture.tearDownClass)
    fixture = ScalarFixture()
    if name == "boolean":
        return fixture._boosted_esper(10660130, return_source=False)

    game, _, _ = fixture.start(121_608_201, active="B", controller="C", pools={
        "A": {"G": 1}, "B": {"R": 2}, "C": {"U": 1, "C": 2}, "D": {"W": 1},
    })
    fixture.begin_resolution(game, "C")
    return game
