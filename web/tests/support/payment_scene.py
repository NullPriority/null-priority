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
