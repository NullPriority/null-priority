"""A nonland entry name, with two previously castable instants in another hand."""

from test_entry_card_name_static_restrictions import EntryCardNameStaticRestrictionsTests


def build_entry_name_scene(stack):
    class NameFixture(EntryCardNameStaticRestrictionsTests):
        """Keep this game's private catalog alive through the witness."""

    NameFixture.setUpClass()
    stack.callback(NameFixture.tearDownClass)
    fixture = NameFixture()
    game = fixture.session(20140615)
    source = fixture.add(game.engine, "Meddling Mage", zone="hand")
    shot = fixture.add(game.engine, "Shock", seat="B", zone="hand", ref="private-shot")
    other = fixture.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref="private-bolt")
    fixture.add(game.engine, "Mountain", seat="B")
    for card in (source, shot, other):
        fixture.assert_closed(game, card)
    fixture.prepare(game, mana={"W": 1, "U": 1})
    fixture.checkpoint(game)
    fixture.cast_for(game, "A", source)
    fixture.priority(game, "B")
    for card in (shot, other):
        fixture.assertIsNotNone(fixture.action(game, "B", card))
    decision = fixture.resolve(game)
    fixture.assertEqual("replacement.order", decision.kind)
    return game
