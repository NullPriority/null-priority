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


def build_stonehewer_scene(stack):
    """Seed priority only. The signed-in player must activate and make both choices."""
    from test_fixed_attachment_actions import EquipmentSearchAttachmentTests

    class SearchFixture(EquipmentSearchAttachmentTests):
        pass

    SearchFixture.setUpClass()
    stack.callback(SearchFixture.tearDownClass)
    fixture = SearchFixture()
    game = fixture.session(701_230_147)
    giant = fixture.add(game.engine, "Stonehewer Giant", ref="A91")
    giant.acquired_control_turn_count = -1
    fixture.add(game.engine, "Elvish Lookout", ref="A92")
    fixture.add(game.engine, "Tel-Jilad Chosen", ref="A93")
    fixture.add(game.engine, "Grizzly Bears", seat="B", ref="B91")
    fixture.add(game.engine, "Stormrider Rig", zone="library", ref="A94")
    fixture.add(game.engine, "Unsummon", zone="library", ref="A95")
    fixture.assert_closed(game, giant)
    fixture.prepare(game, mana={"W": 1, "C": 1})
    fixture.checkpoint(game)
    return game
