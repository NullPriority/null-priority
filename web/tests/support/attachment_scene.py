"""Gift of Immortality returns after the enchanted merged creature dies."""

from test_attachment_source_return import GiftOfImmortalityNativeTests
from test_mutate_cast_native import MutateCastNativeTests


def build_attachment_scene(stack):
    class AttachmentFixture(GiftOfImmortalityNativeTests):
        """Keep the scene's card database available through browser reconnects."""

    AttachmentFixture.setUpClass()
    stack.callback(AttachmentFixture.tearDownClass)
    fixture = AttachmentFixture()
    game, aura, body, private = fixture.world(40076012, owner="A")
    mutate = fixture.add(game.engine, "Glowstone Recluse", zone="hand", ref="gift-recluse")
    removal = fixture.add(game.engine, "Murder", zone="hand")
    fixture.add(game.engine, "Grizzly Bears", seat="C", ref="gift-excluded-creature")
    fixture.assert_closed(game, mutate)
    fixture.init_scene(game, mana={"C": 12, "W": 2, "B": 2, "G": 2})
    fixture.begin(game, aura, body)
    MutateCastNativeTests.mutate(fixture, game, mutate, body)
    MutateCastNativeTests.choose_merge(fixture, game, "bottom")
    fixture.assertIsNone(fixture.resolve(game))
    fixture.cast_for(game, "A", removal, [body.ref])
    MutateCastNativeTests._complete_public_departure_order(fixture, game, "A", (body, mutate))
    fixture.expect_death_trigger(game, aura, body)
    fixture.assertIsNone(fixture.resolve(game))
    fixture.next_end_step(game)
    decision = fixture.resolve(game)
    fixture.assertEqual(("aura.entry", ["A"]), (decision.kind, decision.actors))
    fixture.assert_hidden(game, private)
    return game
