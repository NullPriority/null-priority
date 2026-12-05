"""Command-zone Sphinx cost component and strict source mutations."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from quorune.rules.eminence_sphinx_cost import (
    CAPABILITY, EVENT, EminenceSphinxCostHandler, compiler_component, descriptor, runtime_dependencies,
)

BODY = ('Eminence — As long as The Ur-Sphinx is in the command zone or on the battlefield, '
        'other Sphinx spells you cast cost {1} less to cast.')


class EminenceSphinxCostTests(unittest.TestCase):
    def test_printed_source_grammar_and_other_sphinx_qualification(self):
        from _quorune_rules_native import native_eminence_sphinx_applies
        self.assertIsNotNone(compiler_component(BODY,card_name='The Ur-Sphinx'))
        for changed in (BODY.replace('other Sphinx','Sphinx'), BODY.replace('{1}','{2}'),
                        BODY.replace('command zone','graveyard'), BODY.replace('The Ur-Sphinx','Another')):
            self.assertIsNone(compiler_component(changed,card_name='The Ur-Sphinx'))
        self.assertTrue(native_eminence_sphinx_applies('first','second',['sphinx'],False))
        self.assertFalse(native_eminence_sphinx_applies('first','first',['sphinx'],False))
        self.assertFalse(native_eminence_sphinx_applies('first','second',['dragon'],False))
        self.assertFalse(native_eminence_sphinx_applies('first','second',['sphinx'],True))
        with patch('quorune.rules.eminence_sphinx_cost.native_eminence_sphinx_cost_body',return_value=None):
            self.assertIsNone(compiler_component(BODY,card_name='The Ur-Sphinx'))

    def test_runtime_requires_original_static_component_and_exact_payload(self):
        program=SimpleNamespace(event=EVENT,active_zone='all',handlers=(descriptor(),),effects=(),
            event_condition=None,target_schema=None,cost_schema=None,capability_dependencies=(CAPABILITY,))
        self.assertEqual((CAPABILITY,),runtime_dependencies(program))
        self.assertEqual(1,len(EminenceSphinxCostHandler().lower(descriptor(),None)))
        for changed in ({'active_zone':'battlefield'},{'event':'activate'},{'effects':({'op':'draw'},)},
                        {'handlers':({**descriptor(),'amount':2},)}, {'handlers':({'handler_id':descriptor()['handler_id']},)}):
            with self.subTest(changed=changed),self.assertRaises((ValueError,TypeError)):
                runtime_dependencies(SimpleNamespace(**{**vars(program),**changed}))
