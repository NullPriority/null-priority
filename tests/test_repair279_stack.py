from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock

from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from quorune.errors import GameRuleError
from quorune.rules import token_entry_resolution_ordinal as token
from quorune.stack_resolution import (
    ResolutionCompleted, bind_ability_resolution_ordinals, _finish_pending_ordinal,
)
from quorune.spell_mana_counts import SpellManaSpentCounts
from quorune.zone_object_state import mark_resolving_cast_facts


class StackTests(unittest.TestCase):
    def setUp(self):
        self.events = []
        program = NS(effects=(token.instruction(),), handlers=(), event="permanent.enter",
                     active_zone="battlefield", event_condition=token.CONDITION, ability_id="trigger:x",
                     trigger_limit=None, target_schema=None, cost_schema=None,
                     capability_dependencies=token.DEPENDENCIES, coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,))
        self.host = NS(semantics=NS(get=lambda key: program), semantic_program_is_current_trusted=lambda p: p is program,
                       state=NS(turn_sequence=1, turn_history=NS(schema_version=1, turn_sequence=1)),
                       _current_turn_history=lambda kind: self.events,
                       _record_turn_history=lambda kind, **kwargs: self.events.append(NS(**kwargs)))

    def ability(self, copied):
        context = dict(event="permanent.enter", token=True, to="battlefield",
                       source_logical_object_id="source:1", targets_revalidated=True)
        if copied:
            context["copied_from_stack"] = "original"
        return NS(kind="triggered_ability_copy" if copied else "triggered_ability",
                  controller="B" if copied else "A", targets=[], semantic_key="trigger:x",
                  ref="copy" if copied else "original",
                  context=context)

    def bind(self, item):
        return bind_ability_resolution_ordinals(self.host, item, [token.instruction()])

    def test_completion(self):
        copied = self.ability(True)
        self.assertEqual(self.bind(copied)[0]["op"], "life")
        self.assertFalse(self.events)
        _finish_pending_ordinal(self.host, copied)
        _finish_pending_ordinal(self.host, copied)
        original = self.ability(False)
        self.assertEqual(self.bind(original)[0]["op"], "draw")
        _finish_pending_ordinal(self.host, original)
        self.assertEqual([e.actor for e in self.events], ["B", "A"])

    def test_repair279_stack_StackTests_stale(self):
        copied = self.ability(True)
        copied.context["copied_from_stack"] = copied.ref
        with self.assertRaises(GameRuleError):
            self.bind(copied)
        item = self.ability(False)
        self.bind(item)
        item.context["source_logical_object_id"] = "returned"
        with self.assertRaises(GameRuleError):
            _finish_pending_ordinal(self.host, item)
        self.assertFalse(self.events)

    def test_subscription(self):
        host = Mock()
        host.semantics.programs_for_event.side_effect = [(), ("listener",)]
        event = ResolutionCompleted("copy", "triggered_ability_copy", "B")
        event.dispatch(host)
        host._dispatch_semantic_event.assert_not_called()
        event.dispatch(host)
        host._dispatch_semantic_event.assert_called_once_with(
            "stack.resolved", {"stack_ref": "copy", "stack_kind": "triggered_ability_copy", "player": "B"},
            sources=host._semantic_event_sources.return_value)

    def test_repair279_stack_StackTests_payment(self):
        card = NS(zone="stack", annotations={}, object_id="card", logical_object_id="first")
        item = NS(kind="spell", card_object_id="card", context={},
                  mana_spent_counts=SpellManaSpentCounts.from_payment(card, {"W": 1}))
        mark_resolving_cast_facts(card, item)
        card.logical_object_id = "second"
        with self.assertRaises(ValueError):
            mark_resolving_cast_facts(card, item)
        self.assertEqual(card.annotations, {})
