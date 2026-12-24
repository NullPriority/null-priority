"""Stop Nesting Grounds at its counter choice, before the recipient orders replacements."""

from test_chosen_counter_movement import ChosenCounterMovementTests


def build_replacement_scene(stack):
    class CounterFixture(ChosenCounterMovementTests):
        """The database must stay alive through command retries and reconnects."""

    CounterFixture.setUpClass()
    stack.callback(CounterFixture.tearDownClass)
    fixture = CounterFixture()
    game = fixture.session(76551002)
    source = fixture.add(game.engine, "Nesting Grounds")
    fixture.add(game.engine, "Forest")
    donor = fixture.add(game.engine, "Grizzly Bears", ref="chosen-replacement-donor")
    donor.counters.update({"+1/+1": 2, "charge": 1})
    recipient = fixture.add(game.engine, "Grizzly Bears", seat="B", ref="chosen-replacement-recipient")
    scales = fixture.add(game.engine, "Hardened Scales", seat="B")
    season = fixture.add(game.engine, "Doubling Season", seat="B")
    fixture.ready(game, source, scales, season)
    fixture.activate(game, source, "ab2", [donor.ref, recipient.ref])
    fixture.assertEqual(["+1/+1", "charge"], fixture.offer(game)["legal_values"])
    return game
