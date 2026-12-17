"""Replacement installation and payment provenance at real decision boundaries."""

import unittest

import test_saga_announced_counter_allocation as saga
from inherited_composition_fixture import InheritedNativeFixture
import test_draw_exile_play as draw
from quorune.announced_counter_allocation import COUNTER_ALLOCATION_FIELD
from quorune.impulse_access import current_temporary_play_permission
from quorune.mana_spending_model import ManaSpendingMode, ManaSpendingPolicy


class InstallationTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(draw.DrawExilePlayTests.setUpClass.__func__)
    draw_count = draw.DrawExilePlayTests.draw_count

    def test_draw_before_and_after_eruth_resolves(self):
        game = self.session(1217023)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Eruth, Tormented Prophet", zone="hand")
        first, second = [
            self.add(game.engine, "Reach Through Mists", zone="hand", ref=ref)
            for ref in ("early-draw", "late-draw")
        ]
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 1, "U": 3, "R": 1})
        self.checkpoint(game)
        early, middle, late = reversed(game.state.players["A"].zones["library"][-3:])
        before = self.draw_count(game, "A")
        self.cast_for(game, "A", source, reserve={"U": 2})
        self.cast(game, "A", first)
        self.resolve_top(game)
        self.assertEqual("stack", game.state.cards[source.object_id].zone)
        self.assertEqual("hand", game.state.cards[early].zone)
        self.assertEqual(before + 1, self.draw_count(game, "A"))
        self.assertFalse(game.state.players["A"].zones["exile"])
        self.settle(game)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.cast(game, "A", second)
        self.settle(game)
        game = self.replay(game, load=True)
        self.assertEqual(before + 1, self.draw_count(game, "A"))
        self.assertEqual("hand", game.state.cards[early].zone)
        self.assertEqual({middle, late}, set(game.state.players["A"].zones["exile"]))
        for oid in (middle, late):
            card = game.state.cards[oid]
            self.assertIsNotNone(current_temporary_play_permission(game.state, "A", card))
            self.assertIsNone(current_temporary_play_permission(game.state, "B", card))


class PaymentTests(unittest.TestCase):
    def test_any_type_pays_exact_colorless_without_rewriting_cost_or_spent_units(self):
        cost = {"C": 1, "B": 1, "GENERIC": 1}
        pool = {"U": 2, "G": 2}
        declared = {"G": 2, "U": 1}
        color = ManaSpendingPolicy(frozenset({ManaSpendingMode.ANY_COLOR}))
        kind = ManaSpendingPolicy(frozenset({ManaSpendingMode.ANY_TYPE}))
        with self.assertRaises(ValueError):
            color.pay(pool, cost, declared)
        with self.assertRaises(ValueError):
            kind.pay(pool, cost, {"G": 1, "U": 1})
        with self.assertRaises(ValueError):
            kind.pay(pool, cost, {"C": 1, "B": 1, "U": 1})
        left, spent = kind.pay(pool, cost, declared)
        self.assertEqual({"G": 2, "U": 1}, {k: v for k, v in spent.items() if v})
        self.assertEqual({"U": 1}, {k: v for k, v in left.items() if v})
        self.assertEqual({"C": 1, "B": 1, "GENERIC": 1}, cost)
        self.assertEqual({"U": 2, "G": 2}, pool)
        self.assertEqual((left, spent), kind.pay(pool, cost, declared))
        with self.assertRaises(ValueError):
            color.pay(pool, cost, declared)


class TriggerPlacementTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(saga.SagaAnnouncedCounterAllocationTests.setUpClass.__func__)

    def test_mandatory_split_is_removed_only_without_a_legal_creature(self):
        for seat in ("C", "A"):
            with self.subTest(controller=seat):
                game = self.session(603601323)
                source = self.add(game.engine, "Revival of the Ancestors")
                source.counters["lore"] = 1
                creature = self.add(game.engine, "Generic Bound Body", seat=seat)
                lore = self.add(game.engine, "Generic Reflexive Lore", zone="hand")
                self.assert_closed(game, source)
                self.prepare(game, mana={"C": 1, "W": 1, "B": 1, "G": 1})
                self.checkpoint(game)
                self.cast(game, "A", lore, [source.ref])
                decision = self.resolve(game)
                if seat == "A":
                    self.assertEqual(("semantic.target", ["A"]), (decision.kind, decision.actors))
                    result = game.act("pilot:A", {
                        "action_id": "choose", "targets": [creature.ref],
                        "choices": {COUNTER_ALLOCATION_FIELD: {creature.ref: 3}},
                    })
                    self.assertTrue(result.ok, result.summary)
                    self.settle(game)
                else:
                    self.assertIsNone(decision)
                    self.assertEqual("priority", game.state.pending_decision.kind)
                game = self.replay(game, load=True)
                self.assertFalse(game.state.stack)
                self.assertEqual(2, game.state.cards[source.object_id].counters["lore"])
                removed = [event.details["reason"] for event in game.state.events
                           if event.code == "stack.trigger.removed"]
                self.assertEqual(["no_legal_targets"] if seat == "C" else [], removed)
                counters = game.state.cards[creature.object_id].counters
                self.assertEqual(3 if seat == "A" else 0, counters.get("+1/+1", 0))
