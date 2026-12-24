"""Abundance replaces the first of Divination's two draws through native play."""

from test_draw_discard_replacement import DrawDiscardReplacementNativeTests


def build_library_order_scene(stack):
    class AbundanceFixture(DrawDiscardReplacementNativeTests):
        """Keep the native scene database alive until server shutdown."""

    AbundanceFixture.setUpClass()
    stack.callback(AbundanceFixture.tearDownClass)
    fixture = AbundanceFixture()
    game = fixture.session(121072016)
    source = fixture.add(game.engine, "Abundance")
    spell = fixture.add(game.engine, "Divination", zone="hand")
    fixture._library_prefix(game, ("Reach Through Mists", "Divination", "Island", "Plains"))
    fixture.assert_closed(game, source)
    fixture.assert_closed(game, spell)
    fixture.prepare(game, mana={"C": 2, "U": 1})
    fixture.checkpoint(game)
    fixture.cast_for(game, "A", spell)
    fixture.resolve(game)
    fixture._abundance_offer(game)
    return game
