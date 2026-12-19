"""Cycling keyword price and committed discard boundaries."""

from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from quorune.cycling_abilities import (
    CyclingAbilityError, CyclingActivation, compile_ordinary_cycling_ability,
    compile_typecycling_ability,
)
from quorune.errors import GameRuleError
from quorune.rules.activation.commit import _dispatch_cycling_event


class CyclingBoundaryTests(unittest.TestCase):
    def test_price_is_independent_of_activation_payment(self):
        for compiler, keyword, text, symbols in (
            (compile_ordinary_cycling_ability, "Cycling", "{X}{1}{U}", 1),
            (compile_typecycling_ability, "Mountaincycling", "{2}", None),
            (compile_ordinary_cycling_ability, "Cycling", "{2}", None),
        ):
            line = f"{keyword} {text}"
            spec = compiler(material_line=line, oracle_line=line, line_index=0)
            activation = CyclingActivation(spec)
            price = activation.keyword_cost
            ability = activation.to_activated_ability()
            self.assertEqual(price.text, text)
            self.assertEqual(price.announced_x_symbols, symbols)
            self.assertTrue(ability.discard_source)
            self.assertNotIn("Discard", price.text)
            self.assertEqual(ability.zones, ("hand",))
            with self.assertRaises((AttributeError, TypeError)):
                ability.mana.clear()
            self.assertEqual(price, activation.keyword_cost)
            self.assertTrue(activation.to_activated_ability().mana)

    def test_unbound_discard_cannot_supply_cycling_identity(self):
        for candidate in (SimpleNamespace(discard_source=True, announced_x_symbols=None), None):
            with self.assertRaises(CyclingAbilityError):
                CyclingActivation(candidate)

    def test_redirected_payment_requires_new_incarnation(self):
        source = SimpleNamespace(object_id="c", logical_object_id="old", ref="ref", owner="A", zone="hand")
        moved = SimpleNamespace(logical_object_id="new", ref="ref", zone="exile")
        host = Mock()
        host.state.cards = {"c": moved}
        host._semantic_event_sources.return_value = ()
        proposal = SimpleNamespace(seat="A")
        item = SimpleNamespace(stack_id="event", source_object_id="c")
        with patch("quorune.rules.activation.commit.enqueue_trigger_batch"):
            _dispatch_cycling_event(host, proposal, item, None)
            host._dispatch_semantic_event.assert_not_called()
            snapshot = (source, {}, "typecycling")
            _dispatch_cycling_event(host, proposal, item, snapshot)
            event, facts = host._dispatch_semantic_event.call_args.args
            self.assertEqual((event, facts["event_id"], facts["cycling_kind"]),
                             ("card.cycled", "event", "typecycling"))
            moved.logical_object_id = "old"
            with self.assertRaises(GameRuleError):
                _dispatch_cycling_event(host, proposal, item, snapshot)
            host._dispatch_semantic_event.assert_called_once()
