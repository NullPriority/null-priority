from __future__ import annotations
import unittest
import common
from dataclasses import replace
from unittest.mock import patch
from quorune.continuous_effect_model import ContinuousEffect, ContinuousOperation, Layer
from quorune.continuous_effects import CharacteristicState, evaluate_continuous_effects


class OpponentKeywordProhibitionCompilerTests(unittest.TestCase):

    def test_ability_loss_preserves_independently_set_color(self):
        context = {'object_id': 'body', 'logical_object_id': 'body@0',
                   'controller': 'B', 'owner': 'B', 'zone': 'battlefield'}
        color = ContinuousEffect(effect_id='red', source_id='paint', layer=Layer.COLOR,
            sublayer='5', timestamp=1, operations=(ContinuousOperation('set_colors', ('R',)),))
        grant = ContinuousEffect(effect_id='fly', source_id='wing', layer=Layer.ABILITY,
            sublayer='6', timestamp=2, operations=(ContinuousOperation('add_ability', 'Flying'),))
        loss = ContinuousEffect(effect_id='lose', source_id='blank', layer=Layer.ABILITY,
            sublayer='6', timestamp=3, operations=(ContinuousOperation('remove_all_abilities'),))
        for effects, colors, abilities in (
            ((grant, color), ['R'], ['Flying']),
            ((loss, grant, color), ['R'], []),
            ((loss, grant), ['U'], []),
        ):
            with self.subTest(effects=effects):
                base = CharacteristicState('Body', controller='B', card_types={'creature'}, colors={'U'})
                result = evaluate_continuous_effects(base, effects, context=context).characteristics
                self.assertEqual(colors, result['colors'])
                self.assertEqual(abilities, result['abilities'])

    def test_named_loss_and_prohibition_clear_only_the_last_landwalk_label(self):
        context = {'object_id': 'body', 'logical_object_id': 'body@0',
                   'controller': 'B', 'owner': 'B', 'zone': 'battlefield'}

        def effect(name, timestamp, op, value):
            return ContinuousEffect(effect_id=name, source_id=name, layer=Layer.ABILITY,
                sublayer='6', timestamp=timestamp, operations=(ContinuousOperation(op, value),))

        from quorune.continuous_native import evaluate_static_layers

        def checked_native(*args, **kwargs):
            evaluated = evaluate_static_layers(*args, **kwargs)
            self.assertIsNotNone(evaluated, "expected native layer evaluation")
            return evaluated

        for op in ('remove_ability', 'prohibit_ability'):
            for other in ([], ['Forestwalk'], ['Snow Islandwalk']):
                loss = effect('loss', 2, op, 'islandwalk')
                grant = effect('grant', 3, 'add_ability', 'Islandwalk')
                early = replace(grant, timestamp=1)
                for effects, regained in (((loss,), False), ((loss, early), False),
                                          ((grant, loss), op == 'remove_ability')):
                    with self.subTest(op=op, other=other, effects=effects):
                        def evaluate():
                            base = CharacteristicState('Body', controller='B', card_types={'creature'},
                                power=2, toughness=2,
                                abilities=['Landwalk', 'Islandwalk', 'Islandwalk', 'Flying', *other])
                            return evaluate_continuous_effects(base, effects, context=context).characteristics

                        with patch('quorune.continuous_native.evaluate_static_layers',
                                   side_effect=checked_native) as native:
                            result = evaluate()
                            native.assert_called_once()
                        with patch('quorune.continuous_native.evaluate_static_layers', return_value=None):
                            self.assertEqual(result, evaluate())
                        abilities = result['abilities']
                        self.assertEqual(int(regained), abilities.count('Islandwalk'))
                        self.assertIn('Flying', abilities)
                        self.assertEqual(other, [name for name in abilities if name in
                                                 ('Forestwalk', 'Snow Islandwalk')])
                        if not regained:
                            self.assertEqual(bool(other), 'Landwalk' in abilities)
