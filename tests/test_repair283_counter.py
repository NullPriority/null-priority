import unittest
from types import SimpleNamespace as NS

from quorune.counter_state import CounterStateError, ticket_debit
from quorune.model import PlayerState
from quorune.rules.activation.commit import ActivationProposalError, _commit_resource_costs


class CounterPaymentTests(unittest.TestCase):
    def pay(self, tickets):
        a, b = PlayerState("A", "Alice"), PlayerState("B", "Bob")
        self.state = NS(cards={}, players={"A": a, "B": b}, timestamp_sequence=1,
                        keyword_counter_timestamp_version=2)
        a.counters["ticket"] = tickets
        b.counters["ticket"] = 10
        a.energy = 9
        from quorune.abilities import parse_activated_abilities
        ability, = parse_activated_abilities(card_name="Tester", oracle_text="{TK3}: Draw a card.")
        self.assertEqual(ability.ticket_payment, 3)
        _commit_resource_costs(self, NS(seat="A", details={}), None, ability, {}, None)
        return a.counters, a.energy, b.counters, self.state.timestamp_sequence

    def test_repair283_counter_CounterPaymentTests_exact_payment(self):
        result = self.pay(3)
        self.assertEqual(result[:3], ({}, 9, {"ticket": 10}))
        self.assertEqual(result, self.pay(3))
        self.assertEqual(self.pay(5)[0], {"ticket": 2})

    def test_short_payment(self):
        with self.assertRaises(ActivationProposalError):
            self.pay(2)
        a, b = self.state.players.values()
        self.assertEqual((a.counters, a.energy, b.counters, self.state.timestamp_sequence),
                         ({"ticket": 2}, 9, {"ticket": 10}, 1))
        for amount in (False, True, -1, 0, 1.0):
            with self.assertRaises(CounterStateError):
                ticket_debit("A", amount)

    def test_departure_filter(self):
        from quorune.compiler.counter_movement_templates import (
            departure_counter_transfer_binding, fixed_counter_movement_trigger_result)
        from quorune.semantic_choices.departure_counter_transfer import (
            DepartureCounterTransferHandler, SemanticChoiceError)
        from quorune.rules.departure_counter_transfer import DEPARTURE_PREFIX, departure_counter_snapshot
        query = NS(active_seats=("A", "B"), object=lambda ref, zones: NS(
            phased_out=False, controller="A", logical_object_id="A:1"))
        context = NS(actor="A", stack_controller="A", stack_label="transfer", stack_ref="item", query=query)
        original = {"charge": 2, "lore": 1}
        frozen = departure_counter_snapshot(original)
        original["charge"] = 99
        for words, expected in (
            ("those", [("charge", 2), ("lore", 1)]),
            ("its charge", [("charge", 2)]),
            ("its lore and -1/-1", [("lore", 1)]),
        ):
            line = DEPARTURE_PREFIX + "put " + words + " counters on target permanent you control."
            spec = departure_counter_transfer_binding(line)
            binding = NS(event=NS(value=spec.event), variant=spec.variant, body=spec.body,
                         active_zone=spec.active_zone, event_condition=spec.condition)
            _, (effect,), _, _ = fixed_counter_movement_trigger_result(binding, binding.body)
            resolved = dict(effect, card="target", player="A", counters=frozen)
            handler = DepartureCounterTransferHandler()
            intent, = handler.prepare(resolved, context).preparation_intents
            self.assertEqual([(p.counter_name, p.amount) for p in intent.placements], expected)
            with self.assertRaises(SemanticChoiceError):
                handler.prepare(dict(resolved, recipient_identity="A:2"), context)
        for malformed in ("lore and lore", "lore or charge", "any", "lore. Draw a card"):
            self.assertIsNone(departure_counter_transfer_binding(line.replace("lore and -1/-1", malformed)))

    def test_sacrifice_snapshot(self):
        from tests.test_zack_fair_c10 import ZackFairC10Tests
        class Fixture(ZackFairC10Tests):
            pass
        Fixture.setUpClass()
        self.addCleanup(Fixture.tearDownClass)
        f = Fixture()
        game = f.session(930295)
        source = f.add(game.engine, "Zack Fair")
        target = f.add(game.engine, "Generic Bound Body")
        source.counters.update(charge=2, lore=1)
        f.assert_closed(game, source)
        f.prepare(game, mana={"C": 1})
        f.checkpoint(game)
        f.priority(game, "A")
        ability, = [a for a in game.engine._activated_abilities(source) if a.sacrifice_source]
        old = source.logical_object_id
        command = {"action_id": f"activate:{source.ref}:{ability.ability_id}",
                   "targets": [target.ref], "pay": "auto"}
        self.assertTrue(game.act("pilot:A", command).ok)
        game = f.replay(game, load=True)
        self.assertNotEqual(game.state.cards[source.object_id].logical_object_id, old)
        f.resolve(game)
        self.assertEqual(game.state.cards[target.object_id].counters, {"charge": 2, "lore": 1})
        f.replay(game, load=True)

    def test_stale_sacrifice(self):
        from unittest.mock import patch
        from quorune.rules.activation.commit import _activation_source_and_mana_information
        with patch("quorune.public_quantity_mana_runtime.capture_mana_source_information", return_value={}), \
             patch("quorune.rules.exile_creature_value_mana.is_ability", return_value=False), \
             patch("quorune.rules.sacrificed_source_inheritance.capture", return_value={"facts": {}}):
            with self.assertRaisesRegex(ActivationProposalError, "original sacrifice source"):
                _activation_source_and_mana_information(
                    self, NS(seat="A"), None, NS(logical_object_id="new"),
                    NS(sacrifice_source=True), {}, "old", (), None)
