"""CR 702.157b / 702.175b. Guard precompiled fees and immutable copy facts."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT
from quorune.card_programs.admission import REQUIRES_COMPLETE_CARD_PROGRAM_FIELD
from quorune.paid_entry_copy_model import PAID_ENTRY_COPY_HANDLER, PaidEntryCopySpec
from quorune.rules.casting import paid_entry_copy_costs as costs


class PaidEntryBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.vector = dict.fromkeys(('GENERIC', 'W', 'U', 'B', 'R', 'G', 'C'), 0)
        self.first = PaidEntryCopySpec('front:n1', {**self.vector, 'GENERIC': 1}, 'squad')
        self.second = PaidEntryCopySpec('front:n2', {**self.vector, 'GENERIC': 3}, 'squad')

    def schema(self, text, specs):
        record = SimpleNamespace(layout='normal', faces=(), oracle_text=text, oracle_id='fixture:boundary')
        handlers = tuple({'handler_id': PAID_ENTRY_COPY_HANDLER, 'schema_version': 1,
                          'event': 'cast.cost', REQUIRES_COMPLETE_CARD_PROGRAM_FIELD: True,
                          'paid_copy': spec.to_dict()} for spec in specs)
        program = SimpleNamespace(handlers=handlers)
        semantics = SimpleNamespace(runtime_handler_programs_for_oracle=lambda *args, **kwargs: (program,))
        host = SimpleNamespace(card_record=lambda card: record, semantics=semantics,
                               semantic_program_is_current_trusted=lambda program: True)
        # Isolate the defense behind the trust gate. Never register these programs.
        with patch.object(costs, 'program_has_complete_card_program_admission', return_value=True):
            return costs.with_paid_entry_copy_cost_schema(
                host, SimpleNamespace(annotations={}), {}, suppress_source_costs=False)

    def test_incomplete_precompiled_siblings_and_crossed_keywords_stay_closed(self):
        for keyword in ('squad', 'offspring'):
            spec = PaidEntryCopySpec('front:n1', self.first.requirements, keyword)
            line = keyword.title() + ' {1}'
            self.assertEqual({'paid_entry_copy': spec.to_dict()}, self.schema(line, [spec]))
            for sibling in ('Squad {3}', 'Offspring {3}', 'Offspring {X}', 'Squad—Discard a card.'):
                with self.subTest(keyword=keyword, sibling=sibling):
                    self.assertIsNone(self.schema(line + '\n' + sibling, [spec]))
            other = 'Squad' if keyword == 'offspring' else 'Offspring'
            self.assertIsNone(self.schema(other + ' {1}', [spec]))
        self.assertIsNone(self.schema('Squad {1}\nSquad {3}', [self.first, self.second]))

    def test_partial_squad_submission_cannot_default_a_second_payment(self):
        schema = {'paid_entry_copy': [self.first.to_dict(), self.second.to_dict()]}
        options = [{'id': 'normal', 'requirements': self.vector.copy()}]
        both = 'normal+squad:front:n1+squad:front:n2'
        counts = {'squad_count:front:n1': 2, 'squad_count:front:n2': 1}
        for name, count in counts.items():
            self.assertFalse(costs.expand_paid_entry_copy_costs(
                options, schema, response={'cost_option': both, name: count}))
        paid, = costs.expand_paid_entry_copy_costs(options, schema, response={'cost_option': both, **counts})
        self.assertEqual(5, paid['requirements']['GENERIC'])
        self.assertEqual({'front:n1': 2, 'front:n2': 1}, paid['paid_entry_copy']['count'])
        self.assertEqual(self.vector, options[0]['requirements'])

    def test_copied_spell_carries_independent_payments_without_aliasing(self):
        from quorune.model import CardInstance
        from quorune.paid_entry_copy_model import EntryPayment, payment_context
        from quorune.selection.copy_targets import stack_copy_context
        from quorune.zone_object_state import mark_resolving_paid_entry_copy, stack_entry_cast_facts

        payments = (EntryPayment('front:n1', 'squad', 2), EntryPayment('front:n2', 'offspring', 1))
        original = SimpleNamespace(context={'paid_entry_copy': payment_context(payments)},
                                   ref='original', label='Original', kind='spell')
        copied = stack_copy_context(original, {}, {}, permanent_spell=True, characteristics={'name': 'Original'})
        card = CardInstance(object_id='copy-object', ref='copy-ref', oracle_id='fixture:paid-copy',
            printed_name='Copy', owner='B', controller='B', zone='stack', object_kind='spell_copy')
        mark_resolving_paid_entry_copy(card, copied)
        copied['paid_entry_copy']['count']['front:n1'] = 9
        copied['paid_entry_copy']['instance_id'].reverse()
        self.assertEqual(payment_context(payments), original.context['paid_entry_copy'])
        self.assertEqual(payment_context(payments), stack_entry_cast_facts(card)['paid_entry_copy'])
