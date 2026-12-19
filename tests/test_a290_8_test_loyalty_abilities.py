from __future__ import annotations
import unittest
import common
import test_loyalty_abilities as fixtures
from quorune.abilities import parse_activated_abilities


class LoyaltyAbilityRuleTests(unittest.TestCase):
    setUpClass = fixtures.LoyaltyAbilityRuleTests.__dict__["setUpClass"]
    tearDownClass = fixtures.LoyaltyAbilityRuleTests.__dict__["tearDownClass"]
    make_engine = fixtures.LoyaltyAbilityRuleTests.__dict__["make_engine"]
    prepare_main = fixtures.LoyaltyAbilityRuleTests.__dict__["prepare_main"]
    add_test_permanent = fixtures.LoyaltyAbilityRuleTests.__dict__["add_test_permanent"]

    def test_multiple_fixed_symbols_combine_before_classification(self):
        for cost, expected in (
            ("+1, −2", -1),
            ("-2, +1", -1),
            ("+1, -2, +3", 2),
            ("+1, −1", 0),
            ("0, 0", 0),
        ):
            with self.subTest(cost=cost):
                ability, = parse_activated_abilities(
                    card_name="Combined Loyalty Relic",
                    oracle_text=f"{cost}: Add {{G}}.",
                )
                self.assertTrue(ability.compiled_cost)
                self.assertEqual(expected, ability.loyalty_delta)
                self.assertFalse(ability.mana_ability)
                self.assertEqual(expected, ability.compact(source_ref="R", zone="battlefield")["loyalty"])
                restored = type(ability).from_dict(ability.to_dict())
                self.assertEqual(expected, restored.loyalty_delta)
                self.assertFalse(restored.mana_ability)

        partial, = parse_activated_abilities(
            card_name="Combined Loyalty Relic",
            oracle_text="+2, Pay an unknown price, −1: Add {G}.",
        )
        self.assertFalse(partial.compiled_cost)
        self.assertTrue(partial.uncompiled_costs)
        self.assertFalse(partial.mana_ability)

    def test_combined_loyalty_uses_one_affordability_check_and_one_event(self):
        engine = self.make_engine(606506)
        self.prepare_main(engine)
        relic = self.add_test_permanent(
            engine,
            ref="A-net-loyalty",
            name="Combined Loyalty Relic",
            type_line="Artifact",
            oracle_text="−3, +2: You gain 1 life.",
        )
        ability, = engine._activated_abilities(relic)
        self.assertEqual(-1, ability.loyalty_delta)
        self.assertEqual(
            ("unpayable", "insufficient_loyalty"),
            engine._ability_availability("A", relic, ability),
        )
        relic.counters["loyalty"] = 1
        self.assertEqual(("payable", None), engine._ability_availability("A", relic, ability))
        start = engine.state.event_sequence
        engine._activate("A", {"source": relic.ref, "ability": ability.ability_id})
        events = [event.details for event in engine.state.events
                  if event.event_id > start and event.code == "cost.loyalty"]
        self.assertEqual(1, len(events))
        self.assertEqual((-1, -1, 0, 1, 0), tuple(events[0][key] for key in (
            "requested_delta", "applied_delta", "placed", "removed", "loyalty",
        )))
        self.assertEqual(0, relic.counters.get("loyalty", 0))
        engine.state.stack.clear()
        relic.counters["loyalty"] = 1
        self.assertEqual(
            ("unavailable", "loyalty_already_activated"),
            engine._ability_availability("A", relic, ability),
        )

    def test_offsetting_loyalty_is_one_activation_even_when_the_net_is_zero(self):
        for net, cost in ((0, "−3, +3"), (2, "−4, +2, +4")):
            with self.subTest(net=net):
                engine = self.make_engine(606507 + net)
                self.prepare_main(engine)
                relic = self.add_test_permanent(
                    engine, ref="A-offsetting", name="Offsetting Relic",
                    type_line="Artifact", oracle_text=f"{cost}: You gain 1 life.",
                )
                ability, = engine._activated_abilities(relic)
                self.assertEqual(net, ability.loyalty_delta)
                self.assertEqual(("payable", None), engine._ability_availability("A", relic, ability))
                start = engine.state.event_sequence
                life = engine.state.players["A"].life
                engine._activate("A", {"source": relic.ref, "ability": ability.ability_id})
                paid, = [event.details for event in engine.state.events
                         if event.event_id > start and event.code == "cost.loyalty"]
                self.assertEqual((net, net, 0), (paid["requested_delta"], paid["placed"], paid["removed"]))
                self.assertEqual(net, relic.counters.get("loyalty", 0))
                self.assertEqual(life, engine.state.players["A"].life)
                item, = engine.state.stack
                self.assertEqual(("activated_ability", relic.object_id),
                                 (item.kind, item.source_object_id))
                engine.state.stack.clear()
                self.assertEqual(
                    ("unavailable", "loyalty_already_activated"),
                    engine._ability_availability("A", relic, ability),
                )
