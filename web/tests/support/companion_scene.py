"""Zirda outside the game, with priority and mana for the special action."""

from test_activated_companion import ActivatedCompanionTests


def build_companion_scene(stack):
    class CompanionFixture(ActivatedCompanionTests):
        """Isolate the trusted companion profile for this live room."""

    CompanionFixture.setUpClass()
    stack.callback(CompanionFixture.tearDownClass)
    fixture = CompanionFixture()
    game = fixture.game(400114)
    fixture.prepare(game, mana={"C": 6})
    fixture.checkpoint(game)
    fixture.priority(game, "A")
    return game
