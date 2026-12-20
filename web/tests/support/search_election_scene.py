"""Two genuine Opposition Agents compete for one delegated library-search result."""

from test_bargain_private_search import BargainPrivateSearchNativeTests


def build_search_election_scene(stack):
    class ElectionFixture(BargainPrivateSearchNativeTests):
        """The library and its private card database outlive individual requests."""

    ElectionFixture.setUpClass()
    stack.callback(ElectionFixture.tearDownClass)
    fixture = ElectionFixture()
    game, _, _ = fixture._controlled_search(71203000)
    return game
