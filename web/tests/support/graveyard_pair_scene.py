"""Native optional copy replacement with ordered exile costs and a private decoy."""

from test_graveyard_pair_copy import GraveyardPairCopyTests


def build_graveyard_pair_scene(stack):
    class PairFixture(GraveyardPairCopyTests):
        """Use the existing compiled graveyard pair fixture for this session."""

    PairFixture.setUpClass()
    stack.callback(PairFixture.tearDownClass)
    fixture = PairFixture()
    game = fixture.session(614_120_21)
    source = fixture.add(game.engine, fixture.copier, zone="hand")
    fixture.add(game.engine, fixture.printed_counter, seat="B", zone="graveyard", ref="GRAVE-COPY")
    fixture.add(game.engine, fixture.power, seat="C", zone="graveyard", ref="GRAVE-POWER")
    fixture.add(game.engine, fixture.ordinary, zone="graveyard", ref="GRAVE-SPARE")
    fixture.add(game.engine, fixture.ordinary, seat="D", zone="hand", ref="HIDDEN-COPY")
    fixture._begin(game, source)
    fixture._option(game)
    return game
