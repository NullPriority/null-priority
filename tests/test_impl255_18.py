"""Repeated fixed Casualty lines retain independent costs before admission."""
from dataclasses import replace
import unittest

import common
from quorune.casualty_model import CasualtyPaymentSet
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.cast_costs import default_cast_cost_component_registry
from test_qualified_zone_event_queries import query_record


class RepeatedCasualtyTests(unittest.TestCase):
    def compile(self, text):
        record = replace(query_record(text), type_line='Sorcery', keywords=('Casualty',))
        return compile_oracle_card(record, capability_registry=load_default_capability_registry())

    def test_repeated_lines_have_independent_guarded_costs(self):
        registry = default_cast_cost_component_registry()
        for threshold in (1, 2):
            with self.subTest(second=threshold):
                ir = self.compile(f'Casualty 2\nCasualty {threshold}\nDraw a card.')
                self.assertNotEqual('exact', ir.status)
                nodes = [node for node in ir.faces[0].nodes if node.event == 'cast.cost']
                self.assertEqual([1, 2], [node.span.line for node in nodes])
                for node in nodes:
                    self.assertFalse(node.exact)
                    self.assertTrue(node.residual_ids)
                    self.assertIn('casting.additional_cost.casualty_repeated_fixed', node.capability_dependencies)
                specs = tuple(spec for node in nodes for handler in node.handlers
                              for spec in registry.lower(handler, None))
                self.assertEqual([('front:casualty:line:1', 2), ('front:casualty:line:2', threshold)],
                                 [(spec.instance_id, spec.minimum_power) for spec in specs])
                a, b = specs
                first = a.payment_fact({'ref': 'bear', 'logical_object_id': 'bear@1'})
                second = b.payment_fact({'ref': 'wolf', 'logical_object_id': 'wolf@1'})
                for raw, expected in ((first, [a]), (second, [b]), ([second, first], [b, a])):
                    paid = CasualtyPaymentSet.from_wire(raw, specs)
                    self.assertEqual(expected, [entry[0] for entry in paid.entries])
                    self.assertEqual(raw, paid.to_wire())
                for bad in ([first, {**second, 'object': first['object']}],
                            [first, {**second, 'instance_id': a.instance_id}]):
                    with self.assertRaises(ValueError):
                        CasualtyPaymentSet.from_wire(bad, specs)

    def test_malformed_sibling_blocks_entire_cost_family(self):
        for line in ('Casualty X', 'Casualty 1, casualty 2', 'Casualty -1', 'Conspire'):
            with self.subTest(line=line):
                ir = self.compile(f'Casualty 2\n{line}\nDraw a card.')
                self.assertNotEqual('exact', ir.status)
                self.assertFalse(any('casualty' in handler for node in ir.faces[0].nodes
                                     for handler in node.handlers))
