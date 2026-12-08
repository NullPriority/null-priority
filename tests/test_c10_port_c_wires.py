"""Independent wire boundaries for the native C10 portability extraction."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from _quorune_rules_native import (
    native_port_c10_life_effect,native_port_c10_life_target,native_port_c10_life_node,
    native_port_c10_plot_choice_start,native_port_c10_plot_choice_answer,
    native_port_c10_pirate_schema,native_port_c10_pirate_effect,native_port_c10_pirate_node,
    native_port_c10_dragon_query,native_port_c10_dragon_query_valid,native_port_c10_dragon_effects,
    native_port_c10_dragon_node,native_port_c10_eminence_descriptor,native_port_c10_eminence_source,
    native_port_c10_life_template,native_port_c10_plot_template,native_port_c10_pirate_template,
    native_port_c10_dragon_template,
    native_port_c10_pirate_qualifies,
)


class C10PortCWireTests(unittest.TestCase):
    def test_c10_port_c_life_modes_require_their_independent_recipient(self):
        mechanic=('target-or-controller-turn-life-repeat',)
        lost=native_port_c10_life_effect('lost');gained=native_port_c10_life_effect('gained')
        self.assertEqual(1,native_port_c10_life_node((lost,),native_port_c10_life_target(),mechanic))
        self.assertEqual(2,native_port_c10_life_node((gained,),None,mechanic))
        self.assertEqual(0,native_port_c10_life_node((lost,),None,mechanic))
        self.assertEqual(0,native_port_c10_life_node(({**lost,'player':'$controller'},),native_port_c10_life_target(),mechanic))
        self.assertEqual(0,native_port_c10_life_node((gained,),None,()))
        self.assertIsNone(native_port_c10_life_template(0))
        self.assertEqual((lost,),native_port_c10_life_template(1)[1])
        self.assertEqual((gained,),native_port_c10_life_template(2)[1])

    def test_c10_port_c_plot_choice_stays_bound_and_private(self):
        effect={'op':'optional_hand_nonland_plot_three','schema_version':1,'player':'A'}
        self.assertTrue(native_port_c10_plot_choice_start(effect,'A','A'))
        self.assertFalse(native_port_c10_plot_choice_start(effect,'A','B'))
        sealed={**effect,'_hand':{'private-card':'i@1'},'_stack_ref':'S1'}
        self.assertEqual([],native_port_c10_plot_choice_answer(sealed,{'cards':[]},'S1'))
        self.assertEqual(['private-card'],native_port_c10_plot_choice_answer(sealed,{'cards':['private-card']},'S1'))
        self.assertIsNone(native_port_c10_plot_choice_answer(sealed,{'cards':['private-card']},'S2'))
        self.assertIsNone(native_port_c10_plot_choice_answer(sealed,{'cards':['private-card','foreign']},'S1'))
        self.assertIsNone(native_port_c10_plot_choice_answer(sealed,{'cards':[],'extra':True},'S1'))

    def test_c10_port_c_pirate_and_dragon_shapes_reject_forged_fields(self):
        pirate=native_port_c10_pirate_effect();schema=native_port_c10_pirate_schema()
        self.assertTrue(native_port_c10_pirate_node((pirate,),schema,('target-controller-three-distinct-pirate-damage',)))
        self.assertFalse(native_port_c10_pirate_node(({**pirate,'duration':'turn'},),schema,('target-controller-three-distinct-pirate-damage',)))
        self.assertFalse(native_port_c10_pirate_qualifies(2));self.assertTrue(native_port_c10_pirate_qualifies(3))
        query=native_port_c10_dragon_query();self.assertTrue(native_port_c10_dragon_query_valid(query))
        self.assertFalse(native_port_c10_dragon_query_valid({**query,'schema_version':True}))
        effects=native_port_c10_dragon_effects();self.assertTrue(native_port_c10_dragon_node(effects,None,('dragon-attack-batch-draw-permanent-entry',)))
        self.assertFalse(native_port_c10_dragon_node(effects,None,()))
        self.assertEqual((pirate,),native_port_c10_pirate_template()[1])
        self.assertEqual(effects,native_port_c10_dragon_template()[1])
        self.assertEqual('optional-hand-nonland-plot-three-v1',native_port_c10_plot_template()[0])

    def test_c10_port_c_eminence_retains_typed_descriptor_and_zone_controller(self):
        desc=native_port_c10_eminence_descriptor('dragon')
        self.assertEqual({'handler_id':'modification.cast-cost.command-or-battlefield-dragon.v1',
            'schema_version':1,'event':'cast.cost.modify','subtype':'dragon','amount':1},desc)
        source=SimpleNamespace(zone='command',controller='A',phased_out=False)
        self.assertTrue(native_port_c10_eminence_source(source,'command','A'))
        self.assertFalse(native_port_c10_eminence_source(source,'battlefield','A'))
        self.assertFalse(native_port_c10_eminence_source(source,'command','B'))

    def test_c10_port_c_mutation_keeps_existing_compile_gate(self):
        from quorune.rules.player_turn_life_repeat import node_capabilities,effect,target
        args={'effects':(effect('lost'),),'target_schema':target(),'mechanic_ids':('target-or-controller-turn-life-repeat',)}
        self.assertTrue(node_capabilities(**args))
        with patch('quorune.rules.player_turn_life_repeat.native_port_c10_life_node',return_value=0):
            self.assertFalse(node_capabilities(**args))
