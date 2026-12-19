import unittest
from unittest.mock import patch

import test_impl241_37 as crew
import test_ordinary_saddle as saddle
from quorune.record import authoritative_state_hash
from quorune.rules.activation import commit as activation
from quorune.rules.casting.commit import _StackPayment


class PriceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build = saddle.build_fixture_database
        modifiers = saddle.ROOT / "tests/fixtures/fixed-spell-cost-reduction-cards.json"
        with patch.object(saddle, "build_fixture_database",
                          lambda files, path: build([*files, modifiers], path)):
            crew.CrewPaymentTests.setUpClass()
        cls.addClassCleanup(crew.CrewPaymentTests.tearDownClass)

    def setup_game(self):
        fixture = crew.CrewPaymentTests()
        session = fixture.session(2906018)
        engine = session.engine
        source = fixture.add(engine, "Mighty Servant of Leuk-o")
        payer = fixture.add(engine, "Hotshot Mechanic")
        reducer = fixture.add(engine, "Goblin Electromancer")
        victim = fixture.add(engine, "Giant Ox", seat="C")
        spells = [fixture.add(engine, "Murder", ref=f"kill-{i}", zone="hand") for i in range(3)]
        fixture.prepare(session, mana={"B": 6, "C": 1})
        fixture.checkpoint(session)
        fixture.cast(session, "A", spells[0], (victim.ref,))
        fixture.until(session, lambda game: game.state.priority_player == "A")
        self.assertEqual(2, session.state.stack[0].context["mana_spent_total"])
        return fixture, session, source, payer, reducer, spells

    def test_reprice_after_removal(self):
        fixture, session, source, payer, reducer, spells = self.setup_game()
        receipt = fixture.activate(session, source, payer)
        prior = [(item.stack_id, _StackPayment.key(item)) for item in session.state.stack]
        self.assertEqual(2, len(prior))
        fixture.cast(session, "A", spells[1], (reducer.ref,))
        self.assertEqual(2, session.state.stack[-1].context["mana_spent_total"])
        fixture.until(session, lambda game: len(game.state.stack) == 2)
        self.assertEqual("graveyard", session.state.cards[reducer.object_id].zone)
        fixture.cast(session, "A", spells[2], (payer.ref,))
        self.assertEqual(3, session.state.stack[-1].context["mana_spent_total"])
        self.assertEqual(0, sum(session.state.players["A"].mana_pool.values()))
        loaded = fixture.replay(session, load=True)
        for game in (session, loaded):
            old = game.state.stack[:-1]
            self.assertEqual(prior, [(item.stack_id, _StackPayment.key(item)) for item in old])
            self.assertEqual(receipt, crew.CrewPaymentReceipt.from_activation(old[1]))

    def test_activation_dispatch_rejects_changed_receipts(self):
        fixture, session, source, payer, _, _ = self.setup_game()
        action = fixture.action(session, source)
        dispatch = activation._dispatch_completed_activation_triggers
        for index, field, value in ((0, "mana_spent_total", 3), (1, "cost_objects", []),
                                    (1, "x_value", 9)):
            def corrupt(host, *args):
                dispatch(host, *args)
                item = host.state.stack[index]
                if field == "x_value":
                    item.x_value = value
                else:
                    item.context[field] = value

            before = authoritative_state_hash(session.state)
            with self.subTest(field=field), patch.object(
                activation, "_dispatch_completed_activation_triggers", side_effect=corrupt
            ) as reached:
                result = session.act("pilot:A", {"action_id": action, "cost_cards": [payer.ref]})
                reached.assert_called_once()
                self.assertFalse(result.ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
        fixture.activate(session, source, payer)
        fixture.replay(session)
