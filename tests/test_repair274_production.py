from types import SimpleNamespace as Obj
from unittest import TestCase
from unittest.mock import Mock, patch

from quorune.abilities import parse_activated_abilities
from quorune.errors import GameRuleError
from quorune.fixed_mana_abilities import FixedManaMode
from quorune.mana import ManaMode
from quorune.mana_activation import (
    _consume_mana_request, _observe_resolved_production, pending_mana_ability, requested_mana_step,
)
from quorune.rules.activation.availability import _loyalty_availability
from quorune.rules.activation.cost_modifiers import LoyaltyQuote, loyalty_quote
from quorune.semantic_runtime.casting_activation_metadata import LoyaltyCostModifier
from quorune.triggered_mana import (
    ManaProduction, TapManaSource, _ManaProvider, modes_with_triggered_mana,
)
from quorune.triggered_mana_model import FixedTriggeredManaSpec


class Production(TestCase):
    def test_self_replacement_but_not_external_replacement_affects_eligibility(self):
        def eligible(text):
            ability, = parse_activated_abilities(card_name="Test", oracle_text=text)
            return ability.mana_ability

        self.assertTrue(eligible("{T}: Add {G}. If you control a Forest, add {G}{G} instead."))
        self.assertFalse(eligible("{T}: Add {G}. If you control a Forest, draw a card instead."))
        self.assertFalse(eligible("Mill a card: Add {G}."))
        self.assertFalse(eligible("{T}: Target player adds {G}."))
        self.assertTrue(eligible("{T}: Add {G}.\nIf you would add mana, draw a card instead."))

    def test_wrong_event_and_nonproducing_triggers_stay_out(self):
        from quorune.compiler.triggered_mana_nodes import _fixed_spec
        self.assertIsNotNone(_fixed_spec("Whenever you tap a land for mana, add {G}."))
        for line in ("Whenever a land enters, add {G}.",
                     "Whenever you tap a land for mana, target player adds {G}.",
                     "Whenever you tap a land for mana, draw a card."):
            self.assertIsNone(_fixed_spec(line))

    def test_immediate_production_and_plan_parity(self):
        source = TapManaSource("id", "v1", "land", frozenset({"land"}), frozenset(), frozenset())
        spec = FixedTriggeredManaSpec("controller", "land", FixedManaMode.from_bundle({"G": 1}))
        providers = (_ManaProvider("A", spec, "p", "bonus", False, None, None),)
        pool = {"G": 0}
        def add(actor, bundle, **kwargs):
            self.assertEqual(actor, "A")
            pool["G"] += bundle["G"]

        host = Obj(_add_mana_to_pool=add, _log=Mock(), state=Obj(stack=[], priority_player="B"))
        base = {"U": 1}
        with patch("quorune.triggered_mana.tap_mana_source", return_value=source), patch(
            "quorune.triggered_mana.fixed_mana_providers", return_value=providers
        ), patch("quorune.mana_activation.queue_mana_tap_triggers"):
            tap, free = modes_with_triggered_mana(
                host, "A", source, (ManaMode(base), ManaMode(base, tap_source=False)), providers,
            )
            self.assertEqual(len(tap.triggered_mana), 1)
            self.assertFalse(free.triggered_mana)
            self.assertFalse(ManaProduction("A", base).outputs(providers))
            self.assertFalse(_observe_resolved_production(host, "A", None, base, None))
            self.assertFalse(_observe_resolved_production(host, "B", source, base, None))
            self.assertFalse(_observe_resolved_production(host, "A", source, {"U": 0}, None))
            self.assertTrue(_observe_resolved_production(host, "A", source, base, None))
            self.assertEqual(pool["G"], tap.triggered_mana[0].bundle.bundle["G"])
            self.assertEqual((host.state.stack, host.state.priority_player), ([], "B"))
            host._log.assert_called_once()

    def test_recursive_pending_and_rollback(self):
        host = object()
        source = Obj(object_id="id", logical_object_id="v1")
        with self.assertRaisesRegex(RuntimeError, "rollback"):
            with pending_mana_ability(host, source, "m"):
                with self.assertRaises(GameRuleError), pending_mana_ability(host, source, "m"):
                    self.fail("Recursive activation")
                with pending_mana_ability(host, source, "other"):
                    source.logical_object_id = "v2"
                    with pending_mana_ability(host, source, "m"):
                        raise RuntimeError("rollback")
        source.logical_object_id = "v1"
        for _ in range(2):
            with pending_mana_ability(host, source, "m"):
                pass

    def test_bound_payment_window(self):
        host = object()
        step = {"source": "land", "bundle": {"G": 1}}
        for identity, window in (("contribution:s:1", True), ("cast:assist:0", False)):
            def consume(actor="A", payment=identity, selected=step):
                _consume_mana_request(host, actor, payment, [selected], window)
            with self.assertRaises(GameRuleError):
                consume()
            with requested_mana_step(host, "A", identity, step):
                with self.assertRaises(GameRuleError):
                    consume("B")
                with self.assertRaises(GameRuleError):
                    consume(payment=identity+"0")
                with self.assertRaises(GameRuleError):
                    consume(selected={"source": "other"})
                consume()
                with self.assertRaises(GameRuleError):
                    consume()

    def test_signed_cost_and_x(self):
        host = Obj(_loyalty_cost_modifier_present=lambda: True, _effective_card_data=lambda _: {},
                   _type_parts=lambda _: ({"planeswalker"}, set(), set()))
        card = Obj(controller="A", counters={"loyalty": 2})
        ability = Obj(loyalty_delta=-3, loyalty_x=False, source_counter_removal_cost=None)
        own = LoyaltyCostModifier("source_controller", "loyalty_increase", 1, "p", "A")
        tax = LoyaltyCostModifier("opponent", "generic_mana_increase", 1, "q", "B")
        with patch("quorune.semantic_runtime.casting_activation_metadata.active_loyalty_cost_modifiers",
                   return_value=(tax, own)), patch("quorune.rules.activation.availability._main_phase_timing",
                   return_value=True), patch("quorune.rules.activation.availability.loyalty_usage_block", return_value=None):
            self.assertEqual(loyalty_quote(host, "A", card, ability), LoyaltyQuote(-2, 1))
            self.assertIsNone(_loyalty_availability(host, "A", card, ability))
            card.counters["loyalty"] = 1
            self.assertEqual(_loyalty_availability(host, "A", card, ability), ("unpayable", "insufficient_loyalty"))
            ability.loyalty_x = True
            for x, expected in ((0, 1), (1, 0), (2, -1), (3, -2)):
                self.assertEqual(loyalty_quote(host, "A", card, ability, announced_x=x).delta, expected)
            with self.assertRaises(ValueError):
                loyalty_quote(host, "A", card, ability, announced_x=True)
            self.assertEqual(card.counters, {"loyalty": 1})

    def test_direct_pool_credit_has_no_tap(self):
        from quorune.mana_provenance import ManaProvenanceHostMixin
        player = Obj(mana_pool={"G": 1}, stats={})
        host = Obj(state=Obj(players={"A": player}))
        with patch("quorune.printed_mana_cost_model.records_mana_origins", return_value=False):
            ManaProvenanceHostMixin._add_mana_to_pool(host, "A", {"U": 2}, source_ref="land")
        self.assertEqual((player.mana_pool["G"], player.mana_pool["U"]), (1, 2))
