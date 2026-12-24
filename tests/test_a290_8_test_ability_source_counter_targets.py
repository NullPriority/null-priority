from __future__ import annotations
import unittest
import common
import test_ability_source_counter_targets as fixtures
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace
from quorune.compiler.counter_templates import targeted_counter_effect_template
from quorune.model import StackItem
from quorune.errors import GameRuleError
from quorune.target_source import TARGETING_SOURCE_CONTEXT, ensure_trigger_targeting_source, pin_targeting_source_departures, stack_targeting_source


class AbilitySourceCounterModelTests(unittest.TestCase):
    host = fixtures.AbilitySourceCounterModelTests.__dict__["host"]

    def test_pending_and_placed_sources_keep_distinct_control_and_departure_facts(self):
        from quorune.trigger_batches import create_pending_trigger_batch, PendingTriggerBatch

        host, source, placed, facts = self.host(version=3)
        placed.controller = 'A'
        ensure_trigger_targeting_source(host, placed)
        waiting = replace(placed, stack_id='waiting', ref='waiting', kind='triggered_ability',
                          controller='B', context=deepcopy(placed.context))
        batch = create_pending_trigger_batch(
            batch_id='pending', ref='pending', items=[waiting.to_dict()],
            apnap_order=('C', 'A', 'B'), turn_sequence=1, priority_epoch=1,
        )
        host.state.pending_trigger_batches.append(batch)
        source.controller = 'C'
        facts['type_line'] = 'Creature'
        pin_targeting_source_departures(host, [source])
        source.zone = 'graveyard'
        source.zone_change_counter += 1
        source.zone = 'battlefield'
        source.zone_change_counter += 1
        facts['type_line'] = 'Artifact'
        source.controller = 'A'
        current = host.state.pending_trigger_batches[0]
        self.assertIsNot(current, batch)
        restored = PendingTriggerBatch.from_dict(current.to_dict())
        self.assertEqual(current.to_dict(), restored.to_dict())
        trigger = StackItem.from_dict(restored.to_dict()['groups'][0]['items'][0])
        activation = StackItem.from_dict(placed.to_dict())
        for frame, controller in ((activation, 'A'), (trigger, 'B')):
            with self.subTest(kind=frame.kind):
                self.assertEqual(controller, frame.controller)
                snapshot = stack_targeting_source(host, frame)
                self.assertEqual('C', snapshot.source_controller)
                self.assertEqual(frozenset({'creature'}), snapshot.card_types)
                self.assertNotEqual(source.logical_object_id, snapshot.logical_object_id)
                self.assertEqual(waiting.context['source_logical_object_id'], snapshot.logical_object_id)

    def test_stale_departure_binding_cannot_partially_update_delayed_or_placed_sources(self):
        from quorune.event_spell_copy_model import SAME_TURN_CAST_KEYWORD_FIELD

        for key, bad in (('logical_object_id', 'wrong'), ('object_ref', 'wrong'),
                         ('object_id', 'wrong')):
            with self.subTest(key=key):
                host, source, item, facts = self.host()
                ensure_trigger_targeting_source(host, item)
                delayed = SimpleNamespace(
                    active=True, condition={SAME_TURN_CAST_KEYWORD_FIELD: 1},
                    source_object_id=source.object_id, source_logical_object_id=source.logical_object_id,
                    stack_template={'context': deepcopy(item.context)},
                )
                host.state.delayed_triggers.append(delayed)
                stale = replace(item, ref='bad', stack_id='bad', context=deepcopy(item.context))
                stale.context[TARGETING_SOURCE_CONTEXT][key] = bad
                host.state.stack.append(stale)
                before = deepcopy((item.context, stale.context, delayed.stack_template))
                facts['type_line'] = 'Creature'
                with self.assertRaises(GameRuleError):
                    pin_targeting_source_departures(host, [source])
                self.assertEqual(before, (item.context, stale.context, delayed.stack_template))
                host.state.stack.pop()
                pin_targeting_source_departures(host, [source])
                self.assertEqual('Creature', item.context[TARGETING_SOURCE_CONTEXT]['type_line'])
                self.assertEqual(item.context, delayed.stack_template['context'])
                delayed.stack_template['context'][TARGETING_SOURCE_CONTEXT][key] = bad
                facts['type_line'] = 'Enchantment'
                before = deepcopy((item.context, delayed.stack_template))
                with self.assertRaises(GameRuleError):
                    pin_targeting_source_departures(host, [source])
                self.assertEqual(before, (item.context, delayed.stack_template))

    def test_ability_source_filter_requires_arrays_through_both_dependency_paths(self):
        from quorune.ability_source_information import (
            ABILITY_SOURCE_INFORMATION_CAPABILITY, ability_source_filter_dependencies,
        )
        from quorune.card_programs.descriptor_requirements import typed_result_amount_runtime_dependencies

        schema = targeted_counter_effect_template(
            'Counter target activated ability from an artifact source.'
        ).target_schema
        for scan in (ability_source_filter_dependencies, typed_result_amount_runtime_dependencies):
            for key, term in (('categories', 'ability'), ('zones', 'stack')):
                for valid in ([term], (term,)):
                    self.assertIn(ABILITY_SOURCE_INFORMATION_CAPABILITY, scan({**schema, key: valid}))
                for bad in ({term: False}, {term}, term, None, [term, term], []):
                    with self.subTest(scan=scan.__name__, key=key, bad=bad), self.assertRaises(ValueError):
                        scan({**schema, key: bad})
