"""A storage land activation with two eligible colorless payment lots."""

from quorune.mana_provenance import add_mana
from test_mana_source_counter_payments import ManaSourceCounterPaymentTests


def build_payment_scene(stack):
    class PaymentFixture(ManaSourceCounterPaymentTests):
        """Keep this session's card database alive through reconnect."""

    PaymentFixture.setUpClass()
    stack.callback(PaymentFixture.tearDownClass)
    fixture = PaymentFixture()
    session, _, _, _, _, _ = fixture.storage_scene("Fungal Reaches")
    add_mana(session.state.players["A"], {"C": 1}, snow=True)
    fixture.checkpoint(session)
    return session


def build_artifact_tap_scene(stack):
    """Only Panacea can tap for X while Sol Ring pays for it."""
    from test_announced_activation_x import AnnouncedActivationXRuntimeTests

    class TapFixture(AnnouncedActivationXRuntimeTests):
        pass

    TapFixture.setUpClass()
    stack.callback(TapFixture.tearDownClass)
    fixture = TapFixture()
    game = fixture.session(71304297)
    source = fixture.add(game.engine, "Necron Overlord", ref="A91")
    source.acquired_control_turn_count = -1
    fixture.add(game.engine, "Sol Ring", ref="A92")
    fixture.add(game.engine, "Panacea", ref="A93")
    fixture.add(game.engine, "Generic Bound Growth", seat="C", zone="hand", ref="C96")
    fixture.prepare(game)
    fixture.checkpoint(game)
    return game


def build_artifact_return_scene(stack):
    """Stop at the controller's real decision, after the three cards have moved."""
    from test_graveyard_return_choices import ArtifactCreatureReturnTests

    class ReturnFixture(ArtifactCreatureReturnTests):
        pass

    ReturnFixture.setUpClass()
    stack.callback(ReturnFixture.tearDownClass)
    fixture = ReturnFixture()
    game, source, _ = fixture.scene(60821991, ("Sliver Construct", "Ornithopter of Paradise", "Coretapper"))
    fixture.add(game.engine, "Steel Wall", zone="graveyard", ref="A94")
    fixture.add(game.engine, "Memnite", zone="graveyard", ref="A95")
    fixture.add(game.engine, "Memnite", zone="graveyard", seat="B", ref="B95")
    fixture.add(game.engine, "Steel Wall", zone="hand", seat="C", ref="C96")
    fixture.cast_entry(game, source)
    fixture.offer(game)
    return game
