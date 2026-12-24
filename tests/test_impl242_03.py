"""Independent paid-entry prices and trigger projections, CR 702.157 and 702.175."""
from copy import deepcopy
import json
import unittest

from common import ROOT
from quorune.choice_forms import build_action_form
from quorune.model import CardInstance
from quorune.paid_entry_copy_model import (
    EntryPayment, PaidEntryCopySpec, paid_entry_trigger_context,
    payment_context, validate_paid_entry_copy_fact,
)
from quorune.replacement.immutable import FrozenMap
from quorune.rules.casting.paid_entry_copy_costs import (
    expand_paid_entry_copy_costs, paid_entry_copy_cast_context,
)
from quorune.zone_object_state import mark_resolving_paid_entry_copy, stack_entry_cast_facts


class IndependentEntryTests(unittest.TestCase):
    def setUp(self):
        self.vector = dict.fromkeys(('GENERIC', 'W', 'U', 'B', 'R', 'G', 'C'), 0)
        self.options = [{'id': 'normal', 'kind': 'normal', 'requirements': {**self.vector, 'GENERIC': 3}}]

    def schema(self, keyword):
        return {'paid_entry_copy': [
            PaidEntryCopySpec('front:n1', {**self.vector, 'GENERIC': 1}, keyword).to_dict(),
            PaidEntryCopySpec('front:n2', {**self.vector, 'GENERIC': 3}, keyword).to_dict(),
        ]}

    def projected_batches(self, option):
        # Exercise cast, JSON reload, zone metadata, and the per-observer projection.
        context = json.loads(json.dumps(paid_entry_copy_cast_context(option)))
        card = CardInstance(object_id='o', ref='r', oracle_id='fixture:independent',
            printed_name='Independent', owner='A', controller='A', zone='stack')
        mark_resolving_paid_entry_copy(card, context)
        fact = stack_entry_cast_facts(card)['paid_entry_copy']
        if fact is None:
            return []
        sealed = FrozenMap(validate_paid_entry_copy_fact(FrozenMap(fact)))
        event = FrozenMap({'paid_entry_copy_instance': sealed['instance_id'],
                           'paid_entry_copy_count': sealed['count']})
        batches = []
        for key in ('front:n1', 'front:n2'):
            condition = {'field': 'paid_entry_copy_instance', 'op': 'eq', 'value': key}
            bound = paid_entry_trigger_context(condition, event)
            if bound is not None and bound['paid_entry_copy_instance'] == key:
                batches.append((key, bound['paid_entry_copy_count']))
        self.assertIs(event, paid_entry_trigger_context(None, event))
        self.assertEqual(sealed['count'], event['paid_entry_copy_count'])
        return batches

    def test_bundle_rejects_duplicate_missing_and_crossed_counts(self):
        payments = (EntryPayment('n1', 'squad', 6), EntryPayment('n2', 'offspring', 1))
        fact = payment_context(payments)
        self.assertEqual(fact, validate_paid_entry_copy_fact(json.loads(json.dumps(fact))))
        for change in ({'instance_id': ['n1', 'n1', 'n2']}, {'count': {'n1': 6}},
                       {'count': {'n1': True, 'n2': 1}}, {'count': {'n1': 1, 'n2': 6}},
                       {'keyword': {'n1': 'squad', 'n3': 'offspring'}}, {'schema_version': 1}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_paid_entry_copy_fact({**fact, **change})

    def test_single_squad_six_and_zero_keep_legacy_replay_shape(self):
        spec = self.schema('squad')['paid_entry_copy'][0]
        schema = {'paid_entry_copy': spec}
        unpaid = expand_paid_entry_copy_costs(self.options, schema, response={'squad_count': 0})
        self.assertEqual(self.options, unpaid)
        self.assertEqual({}, paid_entry_copy_cast_context(unpaid[0]))
        rows = expand_paid_entry_copy_costs(self.options, schema,
            response={'cost_option': 'normal+squad:front:n1', 'squad_count': 6})
        paid = next(row for row in rows if row['id'] == 'normal+squad:front:n1')
        self.assertEqual(9, paid['requirements']['GENERIC'])
        self.assertEqual({'schema_version': 1, 'keyword': 'squad', 'instance_id': 'front:n1', 'count': 6},
                         paid_entry_copy_cast_context(paid)['paid_entry_copy'])
        self.assertEqual([('front:n1', 6)], self.projected_batches(paid))

    def test_squad_separate_batches_and_unpaid_sibling(self):
        schema = self.schema('squad')
        rows = expand_paid_entry_copy_costs(self.options, schema, hint=True)
        self.assertEqual([3, 4, 6, 7], [row['requirements']['GENERIC'] for row in rows])
        both = 'normal+squad:front:n1+squad:front:n2'
        form = build_action_form({'id': 'cast:source', 'cost_options': rows}, decision_kind='priority', context={})
        variant = next(row for row in form['variants']['options'] if row['value'] == both)
        self.assertEqual({'squad_count:front:n1', 'squad_count:front:n2'}, {f['name'] for f in variant['fields']})
        submission = {'cost_option': both, 'squad_count:front:n1': 2, 'squad_count:front:n2': 1}
        paid, = expand_paid_entry_copy_costs(self.options, schema, response=submission)
        self.assertEqual(8, paid['requirements']['GENERIC'])
        self.assertEqual([('front:n1', 2), ('front:n2', 1)], self.projected_batches(paid))
        self.assertEqual([], self.projected_batches(rows[0]))
        self.assertEqual([('front:n2', 1)], self.projected_batches(rows[2]))
        self.assertEqual([paid], expand_paid_entry_copy_costs(self.options, schema,
            response=dict(reversed(list(submission.items())))))

    def test_offspring_independent_triggers_and_second_only(self):
        schema = self.schema('offspring')
        unpaid, first, second, both = expand_paid_entry_copy_costs(self.options, schema)
        self.assertEqual([], self.projected_batches(unpaid))
        self.assertEqual([('front:n1', 1)], self.projected_batches(first))
        self.assertEqual([('front:n2', 1)], self.projected_batches(second))
        self.assertEqual([('front:n1', 1), ('front:n2', 1)], self.projected_batches(both))
        self.assertEqual(7, both['requirements']['GENERIC'])
        self.assertEqual(6, second['requirements']['GENERIC'])
        self.assertFalse(expand_paid_entry_copy_costs(self.options, schema,
            response={'cost_option': both['id'], 'squad_count:front:n1': 2}))

    def test_forged_unpaid_and_stale_squad_counts_do_not_change_prices(self):
        schema = self.schema('squad')
        original = deepcopy((self.options, schema))
        for extra in ({'squad_count': 2}, {'squad_count:front:n2': True}, {'squad_count:front:n3': 2},
                      {'squad_count:front:n1': 2}, {'squad_count:front:n2': 0},
                      {'paid_entry_copy': {'instance_id': 'front:n2', 'count': 1}}):
            with self.subTest(extra=extra):
                self.assertEqual([], expand_paid_entry_copy_costs(self.options, schema,
                    response={'cost_option': 'normal+squad:front:n2', **extra}))
                self.assertEqual(original, (self.options, schema))
        duplicate = {'paid_entry_copy': [schema['paid_entry_copy'][0]] * 2}
        self.assertEqual([], expand_paid_entry_copy_costs(self.options, duplicate))
