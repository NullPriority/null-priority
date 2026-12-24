from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

from common import ROOT
from quorune.characteristic_evaluation import type_parts
from quorune.compiler.replicate_nodes import printed_replicate_specs
from quorune.paid_entry_copy_model import paid_entry_trigger_context, printed_paid_entry_spec
from quorune.replicate_model import REPLICATE_HANDLER
from quorune.rules.casting import replicate_costs as costs


class PaymentTests(TestCase):
    def test_repair277_payment_PaymentTests_entry(self):
        for keyword in ('offspring', 'squad'):
            record = NS(oracle_text=keyword.title() + ' {2} (Reminder.)')
            spec = printed_paid_entry_spec(record, 'first', keyword, material_line=keyword + ' {2}')
            self.assertEqual(2, spec.requirements['GENERIC'])
            with self.assertRaises(ValueError):
                printed_paid_entry_spec(record, 'first', keyword, material_line=keyword + ' {1}')
            record.oracle_text += '\n' + keyword.title() + ' {X}'
            with self.assertRaises(ValueError):
                printed_paid_entry_spec(record, 'first', keyword)
        condition = {'field': 'paid_entry_copy_instance', 'op': 'eq', 'value': 'second'}
        event = {'paid_entry_copy_instance': ['first', 'second'],
                 'paid_entry_copy_count': {'first': 2, 'second': 1}}
        self.assertEqual(1, paid_entry_trigger_context(condition, event)['paid_entry_copy_count'])
        for forged in ({'second': 1}, {'first': True, 'second': 1}):
            with self.assertRaises(ValueError):
                paid_entry_trigger_context(condition, dict(event, paid_entry_copy_count=forged))

    def test_repair277_payment_PaymentTests_replicate(self):
        record = NS(oracle_id='fixture', layout='normal', faces=(), type_line='Instant',
                    oracle_text='Replicate {U}' + '\n' * 9 + 'Replicate {2}')
        first, second = printed_replicate_specs(record)
        self.assertEqual('front:replicate:line:10', second.instance_id)
        handlers = [{'handler_id': REPLICATE_HANDLER, 'spec': spec} for spec in (second, first)]
        program = NS(handlers=handlers)
        host = NS(_type_parts=type_parts, card_record=lambda card: record, semantic_program_is_current_trusted=lambda p: True,
                  semantics=NS(runtime_handler_programs_for_oracle=lambda *a, **k: [program]))
        card = NS(annotations={})
        registry = NS(lower=lambda descriptor, ctx: (descriptor['spec'],))
        with patch.object(costs, 'default_cast_cost_component_registry', return_value=registry), \
                patch.object(costs, 'program_has_complete_card_program_admission', return_value=True):
            self.assertEqual((first, second), costs.compiled_replicate_specs(host, card))
            schema = costs.with_replicate_cost_schema(host, card, {}, suppress_source_costs=False)
            base = {'id': 'normal', 'requirements': dict.fromkeys(first.requirements, 0)}
            paid, = costs.expand_replicate_costs([base], schema, response={
                'replicate_count_1': 1, 'replicate_count_2': 2})
            self.assertEqual(4, paid['requirements']['GENERIC'])
            self.assertEqual(1, paid['requirements']['U'])
            self.assertFalse(costs.expand_replicate_costs([base], schema,
                response={'replicate_paid': paid['replicate_paid']}))
            handlers.pop()
            self.assertIsNone(costs.with_replicate_cost_schema(host, card, {}, suppress_source_costs=False))
            record.oracle_text += '\nReplicate {X}'
            self.assertFalse(printed_replicate_specs(record))
