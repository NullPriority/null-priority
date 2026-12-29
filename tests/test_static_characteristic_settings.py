from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document
from tests.engine_card_fixture_support import bind_witness_methods

"""Pinned CR205/611/613: constant live characteristic settings."""

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
from fixture_db_support import write_fixture_card_subset
from inherited_composition_fixture import InheritedNativeFixture
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
import scenario_protocol_fixture as scenario
from quorune.compiler.fixed_characteristic_settings import fixed_characteristic_setting_handler
from quorune.creature_subtypes import CREATURE_SUBTYPES
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.semantic_runtime.fixed_characteristic_settings import FixedCharacteristicSettingsHandler, ConditionalCharacteristicSettingsHandler
from scripts.build_test_database import build_fixture_database
from test_qualified_zone_event_queries import query_record
import test_bound_effect_programs as witnesses
from native_database_fixture import native_database_teardown, finish_bound_native_database


class ConditionalCreatureTypeRemovalTests(unittest.TestCase):
    def test_conditional_type_component_validates_information_layers_and_incarnation(self):
        from quorune.continuous_conditions import FixedPublicStateConditionSnapshot
        from quorune.continuous_effect_model import Layer
        from quorune.continuous_effects import CharacteristicState, evaluate_continuous_effects
        from quorune.semantic_runtime.continuous_components import ContinuousEffectSourceContext
        from quorune.semantic_runtime.fixed_characteristic_settings import ConditionalCreatureTypeRemovalHandler
        from quorune.card_programs.runtime import _component_public_state_snapshot

        text = "As long as your devotion to blue is less than five, this permanent isn't a creature."
        descriptor = fixed_characteristic_setting_handler(text, source_name='Generic God')[1]
        handler = ConditionalCreatureTypeRemovalHandler()
        public = FixedPublicStateConditionSnapshot(source_controller='A', active_player='B',
            controller_hand_count=2, controller_graveyard_card_count=0, controller_life=40,
            opponent_life_totals=(40, 40, 40), turn_sequence=1,
            source_entered_battlefield_turn_sequence=0, source_counters=(), condition_quantity=4)
        context = ContinuousEffectSourceContext(source_object_id='source', source_ref='SOURCE', source_controller='A',
            source_timestamp=1, source_logical_object_id='source@0', component_id='conditional-type', public_state=public)
        effects = handler.lower(descriptor, context)
        self.assertEqual(1, len(effects))
        self.assertEqual(Layer.TYPE, effects[0].layer)
        base = CharacteristicState(name='Source', card_types={'Enchantment', 'Creature'}, subtypes={'God'}, power=3, toughness=4)
        active = evaluate_continuous_effects(deepcopy(base), effects,
            context={'object_id': 'source', 'logical_object_id': 'source@0', 'zone': 'battlefield'}).characteristics
        stale = evaluate_continuous_effects(deepcopy(base), effects,
            context={'object_id': 'source', 'logical_object_id': 'source@1', 'zone': 'battlefield'}).characteristics
        self.assertEqual(['Enchantment'], active['card_types'])
        self.assertEqual([], active['subtypes'])
        self.assertEqual(['Creature', 'Enchantment'], stale['card_types'])
        self.assertEqual((), handler.lower(descriptor, replace(context,
            public_state=replace(public, condition_quantity=5))))
        for invalid in (replace(context, public_state=None), replace(context, source_logical_object_id=None),
                        replace(context, public_state=replace(public, condition_quantity=None))):
            with self.subTest(context=invalid), self.assertRaises(ValueError):
                handler.lower(descriptor, invalid)
        self.assertEqual((True, None), _component_public_state_snapshot(None, descriptor, maximum_layer=Layer.TEXT,
            public_state_resolver=None, setting_state_resolver=None))
        from quorune.semantic_runtime.continuous_components import ContinuousEffectComponentRegistry
        registry = ContinuousEffectComponentRegistry((handler,)).freeze()
        self.assertEqual(Layer.TEXT, registry.source_component_layer(descriptor))
        self.assertEqual(Layer.ABILITY, registry.source_component_layer({'handler_id': 'unclassified'}))
        malformed = {**descriptor, 'unrepresented': True}
        with self.assertRaises(ValueError):
            registry.source_component_layer(malformed)
        with self.assertRaises(ValueError):
            _component_public_state_snapshot(None, malformed, maximum_layer=Layer.TEXT,
                public_state_resolver=None, setting_state_resolver=None)
        for raw in ({**descriptor, 'schema_version': True}, {**descriptor, 'event': 'anything'}):
            with self.assertRaises(ValueError):
                handler.validate(raw)

    def test_type_removal_operation_round_trips_and_rejects_payloads(self):
        from quorune.continuous_effect_model import ContinuousEffect, ContinuousEffectError, ContinuousOperation, Layer

        operation = ContinuousOperation('remove_creature_card_type')
        self.assertEqual(operation, ContinuousOperation.from_dict(json.loads(json.dumps(operation.to_dict()))))
        with self.assertRaises(ContinuousEffectError):
            ContinuousEffect(effect_id='wrong-layer', source_id='source', layer=Layer.COLOR,
                sublayer='5', timestamp=0, operations=(operation,))
        for value in (True, False, 0, '', 'Creature', [], {}):
            with self.subTest(value=value), self.assertRaises(ContinuousEffectError):
                ContinuousOperation('remove_creature_card_type', value)
        with self.assertRaises(ContinuousEffectError):
            ContinuousOperation('remove_creature_card_type', field='subtypes')
        with self.assertRaises(ContinuousEffectError):
            ContinuousOperation.from_dict({**operation.to_dict(), 'extra': True})

    def test_type_removal_retains_only_subtypes_correlated_with_remaining_types(self):
        # Pinned CR 205.1a: Kindred shares the creature subtype set.
        from quorune.continuous_effect_model import ContinuousEffect, ContinuousOperation, ContinuousEffectOrigin, Layer
        from quorune.continuous_effects import CharacteristicState, evaluate_continuous_effects

        operation = ContinuousOperation('remove_creature_card_type', None)
        effect = ContinuousEffect(effect_id='remove-creature-type', source_id='source',
            layer=Layer.TYPE, sublayer='4', timestamp=1, operations=(operation,), origin=ContinuousEffectOrigin.OBJECT)
        cases = (
            ({'Enchantment', 'Creature'}, {'God'}, {'Enchantment'}, set()),
            ({'Kindred', 'Enchantment', 'Creature'}, {'God'}, {'Kindred', 'Enchantment'}, {'God'}),
            ({'Artifact', 'Creature'}, {'Construct', 'Equipment'}, {'Artifact'}, {'Equipment'}),
            ({'Land', 'Creature'}, {'Dryad', 'Forest'}, {'Land'}, {'Forest'}),
            ({'Kindred', 'Enchantment'}, {'God'}, {'Kindred', 'Enchantment'}, {'God'}),
        )
        for types, subtypes, expected_types, expected_subtypes in cases:
            with self.subTest(types=types, subtypes=subtypes):
                base = CharacteristicState(name='Generic Conditional Source', controller='A',
                    card_types=set(types), subtypes=set(subtypes), power=3, toughness=4)
                result = evaluate_continuous_effects(base, (effect,)).characteristics
                self.assertEqual(expected_types, set(result['card_types']))
                self.assertEqual(expected_subtypes, set(result['subtypes']))
                self.assertEqual((3, 4), (result['power'], result['toughness']))
                repeated = evaluate_continuous_effects(base, (effect,
                    replace(effect, effect_id='remove-creature-type-again', timestamp=2))).characteristics
                self.assertEqual(expected_types, set(repeated['card_types']))
                self.assertEqual(expected_subtypes, set(repeated['subtypes']))

    def test_nonowner_unless_creature_setting_threshold(self):
        from quorune.compiler.fixed_characteristic_settings import fixed_characteristic_setting_handler
        from quorune.continuous_conditions import FixedPublicStateConditionSnapshot
        from quorune.object_predicate import NONOWNER_CONTROL_QUERY_CAPABILITY
        from quorune.semantic_runtime.fixed_characteristic_settings import ConditionalCreatureTypeRemovalHandler

        text = "Watcher isn't a creature unless you control three or more permanents you don't own."
        def compile_setting(line):
            return fixed_characteristic_setting_handler(line, source_name='Watcher, the Quiet')

        _, descriptor, required = compile_setting(text)
        self.assertIn(NONOWNER_CONTROL_QUERY_CAPABILITY, required)
        condition = ConditionalCreatureTypeRemovalHandler().validate(descriptor)
        self.assertTrue(condition.quantity.query.controlled_by_nonowner)
        for count in (0, 2, 3, 4):
            snapshot = FixedPublicStateConditionSnapshot('A', 'A', 0, 0, 40, (40,), 1, 1, (),
                                                         condition_quantity=count)
            self.assertEqual(count < 3, condition.matches(snapshot))
        for invalid in (text.replace('Watcher', 'Someone'), text.replace("don't own", "own"),
                        text.replace("you control", "an opponent controls"), text + " Draw a card."):
            self.assertIsNone(compile_setting(invalid))

    def test_devotion_type_removal_compiles_the_complete_generic_condition(self):
        # CR 700.5/700.5a and 613.1d; runtime admission has separate witnesses.
        registry = load_default_capability_registry()
        for colors, threshold in (('blue', 'five'), ('blue and black', 'seven')):
            text = f"As long as your devotion to {colors} is less than {threshold}, this permanent isn't a creature."
            with self.subTest(text=text):
                record = replace(query_record(text), type_line='Enchantment Creature — God', mana_cost='{3}{U}')
                ir = compile_oracle_card(record, capability_registry=registry, capability_profile='commander_review')
                self.assertEqual('exact', ir.status, ir.material_residuals)
                self.assertEqual(1, len(ir.faces[0].nodes))
                self.assertEqual(text, ir.faces[0].nodes[0].text)
                self.assertTrue(ir.faces[0].nodes[0].lowerable)
                self.assertIn('continuous.characteristics.conditional_creature_type_removal', ir.faces[0].nodes[0].capability_dependencies)
                self.assertIn('state_query.devotion.current', ir.faces[0].nodes[0].capability_dependencies)

    def test_devotion_type_subject_domain_and_withdrawn_dependencies_fail_closed(self):
        from quorune.compiler.public_state_queries import fixed_public_state_condition
        for condition in ('your devotion to blue and blue is less than five', 'your devotion to blue is less than zero',
                          'your devotion to blue is less than 0', 'your devotion to blue and black and green is less than seven'):
            self.assertIsNone(fixed_public_state_condition(condition, source_name='Generic God'))
        registry = load_default_capability_registry()
        for body in ("that creature isn't a creature", "target creature isn't a creature", "this permanent isn't a creature and draws a card"):
            text = 'As long as your devotion to blue is less than five, ' + body + '.'
            ir = compile_oracle_card(replace(query_record(text), type_line='Enchantment Creature — God'),
                capability_registry=registry, capability_profile='commander_review')
            self.assertNotEqual('exact', ir.status)
        text = "As long as your devotion to blue is less than five, this permanent isn't a creature."
        record = replace(query_record(text), type_line='Enchantment Creature — God')
        raw = read_capability_registry_document(ROOT / 'quorune/rules/capability-registry.json')
        for capability in ('continuous.characteristics.conditional_creature_type_removal', 'state_query.devotion.current'):
            withdrawn = deepcopy(raw)
            next(row for row in withdrawn['capabilities'] if row['id'] == capability).update(status='blocked', blockers=['withdrawn'])
            ir = compile_oracle_card(record, capability_registry=CapabilityRegistry(withdrawn), capability_profile='commander_review')
            self.assertNotEqual('exact', ir.status)
            self.assertTrue(ir.material_residuals)

    def test_devotion_at_least_condition_compiles_march_of_the_canonized_and_rejects_invalid_thresholds(self):
        from quorune.card_programs.adapters import _compile_best_available_card_program_from_ir
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.compiler.public_state_queries import fixed_public_state_condition
        from quorune.continuous_conditions import FixedPublicStateConditionKind
        from quorune.semantics import SemanticRegistry

        spec = fixed_public_state_condition('your devotion to white and black is seven or greater', source_name='March of the Canonized')
        self.assertIsNotNone(spec)
        self.assertIs(FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST, spec.kind)
        self.assertEqual(7, spec.amount)
        self.assertEqual(('B', 'W'), spec.quantity.mana_colors)
        for bad in (
            'your devotion to blue and blue is seven or greater',
            'your devotion to white is zero or greater',
            'your devotion to white is 0 or greater',
            'your devotion to white and black and green is seven or greater',
        ):
            self.assertIsNone(fixed_public_state_condition(bad, source_name='March of the Canonized'))

        record = replace(
            query_record(
                "At the beginning of your upkeep, if your devotion to white and black is seven or greater, "
                "create a 4/3 white and black Vampire Demon creature token with flying."
            ),
            name='March of the Canonized', type_line='Enchantment', mana_cost='{X}{W}{W}',
        )
        registry = load_default_capability_registry()
        ir = compile_oracle_card(record, capability_registry=registry, capability_profile='commander_review')
        self.assertEqual('exact', ir.status, ir.material_residuals)
        class NoRulings:
            def rulings(self, card): return ()
        program = _compile_best_available_card_program_from_ir(
            NoRulings(), record, ir, semantic_registry=SemanticRegistry(),
            capability_registry=registry, capability_profile='commander_review',
        )
        bound = bind_card_program_runtime(program, capability_registry=registry, profile='commander_review')
        self.assertTrue(bound['strict_capability_ready'], bound['blockers'])


class StaticSettingCompilerTests(unittest.TestCase):
    def test_commander_setting_query_keeps_owner_controller_and_designation_distinct(self):
        from quorune.continuous_effects import CharacteristicState,evaluate_continuous_effects
        from quorune.semantic_runtime.continuous_components import ContinuousEffectSourceContext
        text='Commander creatures you own have base power and toughness 4/7 and are Elves in addition to their other types.'
        compiled=fixed_characteristic_setting_handler(text)
        self.assertIsNotNone(compiled)
        descriptor=compiled[1]
        self.assertIn('state_query.commander.designation',compiled[2])
        self.assertEqual('source_owner',descriptor['target']['controller'])
        self.assertTrue(descriptor['target']['predicate']['commander'])
        context=ContinuousEffectSourceContext(source_object_id='source',source_ref='SOURCE',source_controller='A',
            source_timestamp=3,component_id='commander-setting')
        effects=FixedCharacteristicSettingsHandler().lower(descriptor,context)
        for owner,controller,commander,expected in (('A','B',True,(4,7)),('B','A',True,(2,3)),('A','A',False,(2,3))):
            base=CharacteristicState(name='Receiver',controller=controller,card_types={'Creature'},
                subtypes={'Human'},power=2,toughness=3)
            result=evaluate_continuous_effects(base,effects,context={'object_id':'receiver',
                'logical_object_id':'receiver@0','zone':'battlefield','owner':owner,'controller':controller,
                'commander':commander}).characteristics
            self.assertEqual(expected,(result['power'],result['toughness']))
            self.assertEqual(expected==(4,7),'elf' in {s.lower() for s in result['subtypes']})
        for predicate,relation in (({'commander':False},'source_owner'),({'commander':None},'source_owner'),
                ({'types_all':['artifact']},'source_owner'),({},'source_opponents'),({'owner':'B'},'source_owner')):
            bad=deepcopy(descriptor);bad['target']['predicate'].update(predicate);bad['target']['controller']=relation
            with self.subTest(predicate=predicate,relation=relation),self.assertRaises(ValueError):
                FixedCharacteristicSettingsHandler().validate(bad)
        noncreature=CharacteristicState(name='Commander walker',controller='B',card_types={'Planeswalker'},
            subtypes={'Test'},power=None,toughness=None)
        result=evaluate_continuous_effects(noncreature,effects,context={'object_id':'walker',
            'logical_object_id':'walker@0','zone':'battlefield','owner':'A','controller':'B','commander':True}).characteristics
        self.assertEqual((None,None),(result['power'],result['toughness']))
        self.assertNotIn('elf',{s.lower() for s in result['subtypes']})

    def test_commander_setting_rejects_withdrawn_designation_dependency(self):
        from capability_evidence_support import build_verified_capability_registry
        data=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        next(row for row in data['capabilities'] if row['id']=='state_query.commander.designation').update(
            status='blocked',blockers=['withdrawn designation query'])
        registry = build_verified_capability_registry(data)
        text='Commander creatures you own have base power and toughness 4/7 and are Elves in addition to their other types.'
        ir=compile_oracle_card(replace(query_record(text),type_line='Enchantment'),capability_registry=registry)
        self.assertNotEqual('exact',ir.status)

    def test_conditional_source_setting_preserves_public_condition_and_layer_contract(self):
        from test_qualified_zone_event_queries import query_record
        text = "During your turn, this creature has base power and toughness 5/2."
        ir = compile_oracle_card(query_record(text), capability_registry=load_default_capability_registry())
        self.assertEqual('exact', ir.status, ir.material_residuals)
        node = ir.faces[0].nodes[0]
        self.assertEqual(text, node.text)
        descriptor = node.handlers[0]
        self.assertEqual('source', descriptor['target']['kind'])
        self.assertEqual('controller_turn', descriptor['source_condition']['kind'])
        self.assertEqual((5, 2), (descriptor['modifier']['base_power'], descriptor['modifier']['base_toughness']))

    def test_conditional_source_settings_keep_layers_live_and_source_incarnation_exact(self):
        from quorune.continuous_conditions import FixedPublicStateConditionSnapshot
        from quorune.continuous_effects import CharacteristicState, evaluate_continuous_effects
        from quorune.continuous_effect_model import ContinuousEffect, ContinuousOperation, ContinuousEffectOrigin, Layer
        from quorune.semantic_runtime.continuous_components import ContinuousEffectSourceContext

        cases = (
            ('During your turn, this creature is a Bear with base power and toughness 4/2.',
             {'Bear', 'Equipment'}, {'Artifact', 'Creature'}, 4, 2),
            ('During turns other than yours, this artifact is a 2/3 Gargoyle artifact creature with flying.',
             {'Gargoyle', 'Equipment'}, {'Artifact', 'Creature'}, 2, 3),
        )
        for index, (text, subtypes, types, power, toughness) in enumerate(cases):
            with self.subTest(text=text):
                descriptor = fixed_characteristic_setting_handler(text, source_name='Generic Setting Source')[1]
                public = FixedPublicStateConditionSnapshot(source_controller='A', active_player='A' if index == 0 else 'B',
                    controller_hand_count=2, controller_graveyard_card_count=0, controller_life=40,
                    opponent_life_totals=(40, 40, 40), turn_sequence=1,
                    source_entered_battlefield_turn_sequence=0, source_counters=())
                context = ContinuousEffectSourceContext(source_object_id='source', source_ref='SOURCE',
                    source_controller='A', source_timestamp=1, source_logical_object_id='source@0',
                    component_id='conditional-setting', public_state=public)
                handler = ConditionalCharacteristicSettingsHandler()
                effects = handler.lower(descriptor, context) + (ContinuousEffect(
                    effect_id='counter', source_id='source', layer=Layer.POWER_TOUGHNESS, sublayer='7c',
                    timestamp=0, operations=(ContinuousOperation('modify_power_toughness', [1, 1]),),
                    origin=ContinuousEffectOrigin.OBJECT),)
                base = CharacteristicState(name='Source', controller='A', card_types={'Artifact', 'Creature'},
                    subtypes={'Human', 'Equipment'}, power=1, toughness=1)
                evaluation = {'object_id': 'source', 'logical_object_id': 'source@0', 'zone': 'battlefield', 'owner': 'A'}
                result = evaluate_continuous_effects(deepcopy(base), effects, context=evaluation).characteristics
                self.assertEqual({s.casefold() for s in subtypes}, {s.casefold() for s in result['subtypes']})
                self.assertEqual(types, set(result['card_types']))
                self.assertEqual((power + 1, toughness + 1), (result['power'], result['toughness']))
                self.assertEqual((), handler.lower(descriptor, replace(context, public_state=replace(
                    public, active_player='B' if index == 0 else 'A'))))
                stale = evaluate_continuous_effects(deepcopy(base), effects,
                    context={**evaluation, 'logical_object_id': 'source@2'}).characteristics
                self.assertEqual((2, 2), (stale['power'], stale['toughness']))
                malformed = deepcopy(descriptor); malformed['target']['exclude_source'] = True
                with self.assertRaises(ValueError):handler.validate(malformed)
                with self.assertRaises(ValueError):handler.lower(descriptor, replace(context, public_state=None))
        for text in (
            'As long as you control three or more artifacts, this artifact is a 5/5 creature.',
            'During your turn, this creature has base power and toughness X/X.',
            'During your turn, this creature is a creature with base power and toughness equal to your life total.',
        ):
            self.assertIsNone(fixed_characteristic_setting_handler(text, source_name='Generic Setting Source'))

    def test_conditional_setting_grammar_schema_and_dependency_mutants_fail_closed(self):
        text = 'During your turn, this creature has base power and toughness 5/2.'
        compiled = fixed_characteristic_setting_handler(text, source_name='Generic Setting Source')
        descriptor = compiled[1]
        handler = ConditionalCharacteristicSettingsHandler()
        for field, value in (('source_condition', {'kind': 'unknown'}), ('schema_version', True),
                             ('schema_version', 1)):
            malformed = deepcopy(descriptor); malformed[field] = value
            with self.assertRaises(ValueError):handler.validate(malformed)
        registry = load_default_capability_registry()
        raw = read_capability_registry_document(ROOT / 'quorune/rules/capability-registry.json')
        for cap in ('continuous.characteristics.fixed_public_setting', 'continuous.characteristics.fixed_public_state'):
            blocked = deepcopy(raw)
            next(row for row in blocked['capabilities'] if row['id'] == cap).update(status='blocked', blockers=['setting boundary'])
            ir = compile_oracle_card(query_record(text), capability_registry=CapabilityRegistry(blocked))
            self.assertNotEqual('exact', ir.status)
        with patch('quorune.compiler.runtime_templates.fixed_characteristic_setting_handler', return_value=None):
            self.assertNotEqual('exact', compile_oracle_card(query_record(text), capability_registry=registry).status)
    def test_global_permanent_subject_has_no_fictitious_card_type(self):
        from quorune.compiler.public_state_queries import fixed_characteristic_battlefield_query_subject
        for text in ('All permanents','Other permanents','permanents you control'):
            relation,query,excluded=fixed_characteristic_battlefield_query_subject(text)
            self.assertEqual((),query.types_all)
            self.assertEqual(('battlefield',),query.zones)
        self.assertEqual(('artifact',),fixed_characteristic_battlefield_query_subject('All artifacts')[1].types_all)

    def test_static_settings_preserve_exact_types_colors_and_source_spans(self):
        cases=(
            'Enchanted artifact is a creature with base power and toughness 5/5 in addition to its other types.',
            'Other creatures have base power and toughness 2/2 and are Bears in addition to their other types.',
            'All permanents are colorless.',
            'All creatures are black.',
            'Enchanted creature has base power and toughness 0/4, has defender, loses all other abilities, and is a blue Wall in addition to its other colors and types.',
            'Creatures you control with +1/+1 counters on them have base power and toughness 4/4, have flying, and are Angels in addition to their other types.')
        for text in cases:
            with self.subTest(text=text):
                ir=compile_oracle_card(replace(query_record(text),type_line='Enchantment'),capability_registry=load_default_capability_registry())
                self.assertEqual('exact',ir.status)
                node=ir.faces[0].nodes[0]
                self.assertEqual('static-fixed-characteristic-setting-v1',node.template_id)
                FixedCharacteristicSettingsHandler().validate(node.handlers[0])
                self.assertEqual((0,len(text)),(node.span.start,node.span.end))
        compiled=fixed_characteristic_setting_handler(cases[4])[1]
        modifier=compiled['modifier']
        self.assertTrue(modifier['remove_all_abilities']);self.assertEqual(['Defender'],modifier['add_abilities'])
        self.assertEqual([{'op':'add_colors','values':['U']}],modifier['color_operations'])
        self.assertEqual(0,modifier['base_power']);self.assertEqual(4,modifier['base_toughness'])

    def test_static_setting_unsupported_grammar_and_malformed_descriptors_fail_closed(self):
        for text in ('All lands are Islands.', 'All creatures are named Example.',
                     'All creatures are every creature type.', 'All creatures have base power and toughness X/X.',
                     'As long as you control a creature, all creatures are black.',
                     'Enchanted creature is a Goblin and has "{T}: Draw a card."',
                     'Enchanted creature is a Goblin. You win the game.',
                     'All creatures are enchantments.',
                     'All creatures have base power and toughness 1/1 and have base power and toughness 2/2.',
                     'All creatures have flying and lose all abilities.'):
            self.assertIsNone(fixed_characteristic_setting_handler(text),text)
        base=fixed_characteristic_setting_handler('All creatures have base power and toughness 1/1.')[1]
        for field,value in [('schema_version',True),('event','resolve'),('extra',0)]:
            with self.assertRaises(ValueError):FixedCharacteristicSettingsHandler().validate({**base,field:value})
        missing=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        next(r for r in missing['capabilities'] if r['id']=='continuous.characteristics.fixed_public_setting').update(
            status='blocked',blockers=['Fixed setting owner withdrawn'])
        from capability_evidence_support import build_verified_capability_registry
        registry = build_verified_capability_registry(missing)
        ir=compile_oracle_card(replace(query_record('All creatures have base power and toughness 1/1.'),type_line='Enchantment'),
            capability_registry=registry)
        self.assertNotEqual('exact',ir.status)
        self.assertEqual('exact',compile_oracle_card(query_record('Flying'),capability_registry=registry).status)

    def test_static_setting_creature_subtype_replacement_keeps_artifact_subtypes(self):
        from quorune.continuous_effects import CharacteristicState,evaluate_continuous_effects
        from quorune.semantic_runtime.continuous_components import ContinuousEffectSourceContext
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        descriptor=fixed_characteristic_setting_handler('Enchanted creature is a Demon Spirit.')[1]
        context=ContinuousEffectSourceContext(source_object_id='aura',source_ref='aura',source_controller='A',
            source_timestamp=1,component_id='subtype-witness',attached_object=ContinuousObjectIdentity('body','body@0'))
        effects=FixedCharacteristicSettingsHandler().lower(descriptor,context)
        base=CharacteristicState(name='Subtype witness',controller='B',card_types={'Artifact','Creature'},
            subtypes={'Human','Equipment'},power=2,toughness=3)
        result=evaluate_continuous_effects(base,effects,context={'object_id':'body','logical_object_id':'body@0','zone':'battlefield','owner':'B'}).characteristics
        self.assertEqual({'demon','spirit','equipment'},{s.lower() for s in result['subtypes']})

    def test_static_setting_attachment_incarnation_and_query_codec_remain_closed(self):
        from quorune.continuous_effects import CharacteristicState,evaluate_continuous_effects
        from quorune.semantic_runtime.continuous_components import ContinuousEffectSourceContext
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        descriptor=fixed_characteristic_setting_handler('Enchanted artifact is a creature with base power and toughness 5/5 in addition to its other types.')[1]
        context=ContinuousEffectSourceContext(source_object_id='aura',source_ref='aura',source_controller='A',source_timestamp=3,
            component_id='incarnation-test',attached_object=ContinuousObjectIdentity('body','body@0'))
        effects=FixedCharacteristicSettingsHandler().lower(descriptor,context)
        base=CharacteristicState(name='Artifact witness',controller='B',card_types={'Artifact'})
        result=evaluate_continuous_effects(base,effects,context={'object_id':'body','logical_object_id':'body@1','zone':'battlefield','owner':'B'}).characteristics
        self.assertEqual(['Artifact'],result['card_types']);self.assertIsNone(result['power'])
        malformed=deepcopy(descriptor);malformed['target']['predicate']['types_all']=['permanent']
        with self.assertRaises(ValueError):FixedCharacteristicSettingsHandler().validate(malformed)
        malformed=deepcopy(descriptor);malformed['modifier']['quantity']={'unexpected':0}
        with self.assertRaises(ValueError):FixedCharacteristicSettingsHandler().validate(malformed)


@bind_witness_methods(witnesses.BoundEffectProgramRuntimeTests, "session", "add", "ready", "checkpoint", "resolve", "replay")
class StaticSettingRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add = True

    def test_actual_owned_commander_setting_cast_matches_owner_across_control_and_replays(self):
        from quorune.zone_transitions import ZoneTransitionOwner
        session=self.session(284090);engine=session.engine;zone_owner=ZoneTransitionOwner(engine)
        commanders={seat:next(engine.state.cards[oid] for oid in engine.state.players[seat].zones['command']
            if engine.state.cards[oid].is_commander) for seat in ('A','B')}
        for seat,controller in (('A','B'),('B','A')):
            zone_owner.move_card(commanders[seat].object_id,'battlefield',controller=controller,reason='Setting receiver fixture')
        own=engine.state.cards[commanders['A'].object_id];other=engine.state.cards[commanders['B'].object_id]
        own.counters['+1/+1']=2
        base_other=(engine._numeric_stat(other.object_id,'power'),engine._numeric_stat(other.object_id,'toughness'))
        base_own=(engine._numeric_stat(own.object_id,'power'),engine._numeric_stat(own.object_id,'toughness'))
        token_ref=engine.create_token('A',name='Setting Bystander',
            characteristics={'type_line':'Token Creature — Beast','power':'3','toughness':'4'},
            reason='Noncommander setting control')[0]
        token=engine._resolve_object('A',token_ref)
        background=self.add(engine,'Raised by Giants',zone='hand',ref='OWNED_SETTING')
        self.assert_closed_card(session,background)
        offer=self.ready(session,background,{'G':1,'C':5});self.checkpoint(session)
        for seat in 'BCD':self.assertNotIn(background.ref,json.dumps(session.packet('pilot:'+seat,full=True)['state']))
        before=authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:B',{'action_id':offer['id'],'pay':'auto'}).ok)
        self.assertEqual(before,authoritative_state_hash(session.state))
        self.assertTrue(session.act('pilot:A',{'action_id':offer['id'],'pay':'auto'}).ok)
        self.assertIsNone(self.resolve(session))
        self.assertEqual((12,12),(engine._numeric_stat(own.object_id,'power'),engine._numeric_stat(own.object_id,'toughness')))
        self.assertIn('giant',self.current_types(session,own)[1])
        self.assertEqual(base_other,(engine._numeric_stat(other.object_id,'power'),engine._numeric_stat(other.object_id,'toughness')))
        self.assertNotIn('giant',self.current_types(session,other)[1])
        self.assertEqual((3,4),(engine._numeric_stat(token.object_id,'power'),engine._numeric_stat(token.object_id,'toughness')))
        self.assertNotIn('giant',self.current_types(session,token)[1])
        self.replay(session,load=True)
        # Separate canonical departure-owner control after the replayed cast prefix.
        zone_owner.move_card(background.object_id,'graveyard',reason='Setting source departure fixture')
        self.assertEqual(base_own,(engine._numeric_stat(own.object_id,'power'),engine._numeric_stat(own.object_id,'toughness')))
        self.assertNotIn('giant',self.current_types(session,own)[1])

    def cast_at_priority(self, session, seat, card, targets=()):
        for _ in range(16):
            session.engine.pump()
            decision = session.state.pending_decision
            self.assertEqual('priority', decision.kind)
            if session.state.priority_player == seat:
                break
            self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
        else:
            self.fail('Casting principal did not receive priority')
        actions = session.packet('pilot:' + seat, full=True)['decision']['ctx']['legal']['actions']
        current = session.state.cards[card.object_id]
        matching = [row for row in actions if row['id'] == 'cast:' + current.ref]
        self.assertTrue(matching, {'card': current.printed_name, 'zone': current.zone,
            'reference_changed': current.ref != card.ref, 'phase': session.state.phase, 'step': session.state.step,
            'mana': dict(session.state.players[seat].mana_pool),
            'offered_cast_cards': [row.get('card') for row in actions if row['id'].startswith('cast:')]})
        offered = matching[0]
        accepted = session.act('pilot:' + seat, {'action_id': offered['id'], 'targets': list(targets), 'pay': 'auto'})
        self.assertTrue(accepted.ok, accepted.summary)

    def assert_closed_card(self, session, card):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        program = compile_best_available_card_program(self.db, self.db.lookup(card.printed_name),
            semantic_registry=session.engine.semantics, capability_registry=self.registry, capability_profile='commander_review')
        binding = bind_card_program_runtime(program, capability_registry=self.registry, profile='commander_review')
        self.assertTrue(binding['strict_capability_ready'], binding)
        self.assertEqual('capability_closed', binding['trust_basis'])

    def current_types(self, session, card):
        return session.engine._type_parts(session.engine._effective_card_data(session.state.cards[card.object_id])['type_line'])

    def test_actual_original_thassa_devotion_threshold_retains_abilities_counters_and_replays(self):
        session = self.session(394001); engine = session.engine
        god = self.add(engine, 'Thassa, Deep-Dwelling', zone='hand', ref='devotion-original-thassa')
        blue = self.add(engine, 'Generic Devotion Blue Artifact', zone='hand', ref='devotion-blue-four')
        bounce = self.add(engine, 'Generic Setting Bounce', zone='hand', ref='devotion-blue-bounce')
        counter = self.add(engine, 'Generic Setting Counter Spell', zone='hand', ref='devotion-counter')
        body = self.add(engine, 'Generic Bound Body', seat='B', ref='devotion-foreign-body')
        self.add(engine, 'Forest', ref='devotion-counter-forest')
        private = self.add(engine, 'Generic Bound Growth', seat='C', zone='hand', ref='devotion-private-hand')
        offered = self.ready(session, god, {'U': 20, 'C': 6}); self.assert_closed_card(session, god)
        self.checkpoint(session)
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:D', {'action_id': offered['id'], 'pay': 'auto'}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertTrue(session.act('pilot:A', {'action_id': offered['id'], 'pay': 'auto'}).ok)
        self.assertIn('creature', self.current_types(session, god)[0])  # Creature spell, even below devotion.
        self.resolve(session)
        self.assertEqual({'enchantment'}, self.current_types(session, god)[0])
        self.assertNotIn('god', self.current_types(session, god)[1])
        actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        ability = next(row for row in actions if row['id'].startswith('activate:') and row.get('source') == god.ref)
        self.assertTrue(session.act('pilot:A', {'action_id': ability['id'], 'targets': [body.ref], 'pay': 'auto'}).ok)
        self.resolve(session)
        self.assertTrue(session.state.cards[body.object_id].tapped)
        self.assertEqual({'enchantment'}, self.current_types(session, god)[0])
        self.cast_at_priority(session, 'A', blue)
        session = self.replay(session, load=True)
        self.resolve(session)
        self.assertEqual({'enchantment', 'creature'}, self.current_types(session, god)[0])
        self.assertIn('god', self.current_types(session, god)[1])
        self.cast_at_priority(session, 'A', counter, [god.ref]); self.resolve(session)
        self.assertEqual(1, session.state.cards[god.object_id].counters.get('+1/+1'))
        self.cast_at_priority(session, 'A', bounce, [blue.ref])
        session = self.replay(session, load=True); self.resolve(session)
        self.assertEqual({'enchantment'}, self.current_types(session, god)[0])
        self.assertEqual(1, session.state.cards[god.object_id].counters.get('+1/+1'))
        self.cast_at_priority(session, 'A', blue); self.resolve(session)
        self.assertEqual({'enchantment', 'creature'}, self.current_types(session, god)[0])
        self.assertEqual((7, 6), tuple(session.engine._numeric_stat(god.object_id, stat) for stat in ('power', 'toughness')))
        for viewer in 'ABD':
            self.assertNotIn(private.ref, json.dumps(session.packet('pilot:' + viewer, full=True)))
        self.assertIn(private.ref, json.dumps(session.packet('pilot:C', full=True)))
        self.replay(session, load=True)

    def test_actual_hybrid_devotion_control_change_and_reentry_keep_new_incarnation(self):
        session = self.session(394002); engine = session.engine
        god = self.add(engine, 'Generic Devotion Twin God', zone='hand', ref='devotion-twin-god')
        hybrid = self.add(engine, 'Generic Devotion Hybrid Artifact', zone='hand', ref='devotion-two-hybrid')
        blue = self.add(engine, 'Generic Devotion Single Blue Artifact', zone='hand', ref='devotion-one-blue')
        self.add(engine, 'Generic Devotion Single Blue Artifact', seat='D', ref='devotion-foreign-blue')
        control = self.add(engine, 'Generic Event Subject Control', seat='D', zone='hand', ref='devotion-control')
        self.add(engine, 'Generic Bound Plains', seat='D', ref='devotion-control-payment')
        bounce = self.add(engine, 'Generic Setting Bounce', zone='hand', ref='devotion-god-return')
        private = self.add(engine, 'Generic Bound Growth', seat='C', zone='hand', ref='devotion-private-twin')
        offered = self.ready(session, god, {'U': 5}); self.assert_closed_card(session, god)
        self.checkpoint(session)
        self.assertTrue(session.act('pilot:A', {'action_id': offered['id'], 'pay': 'auto'}).ok); self.resolve(session)
        self.assertNotIn('creature', self.current_types(session, god)[0])
        self.cast_at_priority(session, 'A', hybrid); self.resolve(session)
        self.assertNotIn('creature', self.current_types(session, god)[0])  # Three symbols, not six; opponent mana is excluded.
        self.cast_at_priority(session, 'A', blue); self.resolve(session)
        self.assertIn('creature', self.current_types(session, god)[0])  # Exactly four symbols.
        old_identity = session.state.cards[god.object_id].logical_object_id
        self.cast_at_priority(session, 'D', control, [god.ref])
        session = self.replay(session, load=True); self.resolve(session)
        self.assertEqual('D', session.state.cards[god.object_id].controller)
        self.assertNotIn('creature', self.current_types(session, god)[0])
        self.cast_at_priority(session, 'A', bounce, [god.ref]); self.resolve(session)
        self.assertEqual('hand', session.state.cards[god.object_id].zone)
        self.assertIn('creature', self.current_types(session, god)[0])  # Card outside the battlefield.
        self.cast_at_priority(session, 'A', god); self.resolve(session)
        current = session.state.cards[god.object_id]
        self.assertEqual('A', current.controller)
        self.assertNotEqual(old_identity, current.logical_object_id)
        self.assertIn('creature', self.current_types(session, god)[0])
        self.assertNotIn('haste', session.engine._combat_keywords(current))
        for viewer in 'ABD':
            self.assertNotIn(private.ref, json.dumps(session.packet('pilot:' + viewer, full=True)))
        self.replay(session, load=True)

    def test_actual_devotion_type_removal_precedes_persistent_ability_loss(self):
        session = self.session(394003); engine = session.engine
        god = self.add(engine, 'Thassa, Deep-Dwelling', zone='hand', ref='ability-loss-god')
        blue = self.add(engine, 'Generic Devotion Blue Artifact', ref='ability-loss-devotion')
        aura = self.add(engine, 'Generic Devotion Ability Seal', zone='hand', ref='ability-loss-aura')
        lower = self.add(engine, 'Generic Setting Bounce', zone='hand', ref='ability-loss-lower-devotion')
        restore = self.add(engine, 'Generic Setting Bounce', zone='hand', ref='ability-loss-restore')
        self.add(engine, 'Generic Bound Body', seat='B', ref='ability-loss-legal-activation-target')
        offered = self.ready(session, god, {'U': 8, 'C': 6})
        for card in (god, aura):
            self.assert_closed_card(session, card)
        self.checkpoint(session)
        self.assertTrue(session.act('pilot:A', {'action_id': offered['id'], 'pay': 'auto'}).ok); self.resolve(session)
        self.assertIn('creature', self.current_types(session, god)[0])
        self.cast_at_priority(session, 'A', aura, [god.ref]); self.resolve(session)
        actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        self.assertFalse(any(row['id'].startswith('activate:') and row.get('source') == god.ref for row in actions))
        self.cast_at_priority(session, 'A', lower, [blue.ref])
        session = self.replay(session, load=True); self.resolve(session)
        self.assertEqual('battlefield', session.state.cards[aura.object_id].zone)
        self.assertEqual(god.object_id, session.state.cards[aura.object_id].attached_to)
        self.assertEqual({'enchantment'}, self.current_types(session, god)[0])
        self.cast_at_priority(session, 'A', restore, [aura.ref]); self.resolve(session)
        self.assertEqual({'enchantment'}, self.current_types(session, god)[0])
        actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        self.assertTrue(any(row['id'].startswith('activate:') and row.get('source') == god.ref for row in actions))
        self.replay(session, load=True)

    def test_actual_attacking_god_leaves_combat_and_does_not_rejoin_after_devotion_returns(self):
        from quorune.model import CombatState
        session = self.session(394004); engine = session.engine
        god = self.add(engine, 'Thassa, Deep-Dwelling', ref='combat-devotion-god')
        god.acquired_control_turn_count = -1
        blue = self.add(engine, 'Generic Devotion Blue Artifact', ref='combat-devotion-four')
        bounce = self.add(engine, 'Generic Setting Bounce', zone='hand', ref='combat-devotion-lower')
        private = self.add(engine, 'Generic Bound Growth', seat='C', zone='hand', ref='combat-devotion-private')
        self.ready(session, bounce, {'U': 4}); self.assert_closed_card(session, god)
        engine.permissions.invalidate_current(); engine.state.pending_decision = None
        engine.state.phase = 'combat'; engine.state.step = 'declare_attackers'; engine.state.phase_index = 5
        engine.state.combat = CombatState(); engine._issue_attackers()
        god_identity = god.logical_object_id; blue_identity = blue.logical_object_id
        life = {seat: player.life for seat, player in session.state.players.items()}
        self.checkpoint(session)
        before = authoritative_state_hash(session.state)
        denied = session.act('pilot:D', {'action_id': 'attack', 'attackers': {god.ref: 'B'}})
        self.assertFalse(denied.ok); self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertTrue(session.act('pilot:A', {'action_id': 'attack', 'attackers': {god.ref: 'B'}}).ok)
        self.assertIn(god.object_id, session.state.combat.attackers)
        self.cast_at_priority(session, 'A', bounce, [blue.ref]); self.resolve(session)
        self.assertNotIn('creature', self.current_types(session, god)[0])
        self.assertNotIn(god.object_id, session.state.combat.attackers)
        session = self.replay(session, load=True)
        self.cast_at_priority(session, 'A', blue); self.resolve(session)
        self.assertIn('creature', self.current_types(session, god)[0])
        self.assertNotIn(god.object_id, session.state.combat.attackers)
        for _ in range(48):
            session.engine.pump()
            if session.state.phase != 'combat':
                break
            decision = session.state.pending_decision
            response = {'action_id': 'block', 'blocks': {}} if decision.kind == 'combat.blockers' else {'action_id': 'pass'}
            self.assertTrue(session.act(session.pending_principals()[0], response).ok)
        else:
            self.fail('Combat did not finish')
        self.assertEqual(life, {seat: player.life for seat, player in session.state.players.items()})
        self.assertEqual(god_identity, session.state.cards[god.object_id].logical_object_id)
        self.assertNotEqual(blue_identity, session.state.cards[blue.object_id].logical_object_id)
        for viewer in 'ABD':
            self.assertNotIn(private.ref, json.dumps(session.packet('pilot:' + viewer, full=True)))
        self.replay(session, load=True)

    def test_actual_original_thassa_entry_replacement_and_post_entry_event_use_distinct_devotion(self):
        from quorune.semantic_runtime.zone_replacements import capture_zone_change_replacement_snapshot
        for devotion, expected_entry_creature, expected_draw in ((0, False, 0), (4, False, 1), (5, True, 1)):
            with self.subTest(pre_entry_devotion=devotion):
                session = self.session(394010 + devotion); engine = session.engine
                god = self.add(engine, 'Thassa, Deep-Dwelling', zone='hand', ref='entry-devotion-god')
                observer = self.add(engine, 'Generic Devotion Entry Observer', ref='entry-devotion-observer')
                if devotion >= 4:
                    self.add(engine, 'Generic Devotion Blue Artifact', ref='entry-devotion-four')
                if devotion == 5:
                    self.add(engine, 'Generic Devotion Single Blue Artifact', ref='entry-devotion-one')
                offered = self.ready(session, god, {'U': 1, 'C': 3})
                for card in (god, observer):
                    self.assert_closed_card(session, card)
                hands = {seat: set(session.state.players[seat].zones['hand']) for seat in 'ABCD'}
                self.checkpoint(session)
                self.assertTrue(session.act('pilot:A', {'action_id': offered['id'], 'pay': 'auto'}).ok)
                before_snapshot = authoritative_state_hash(session.state)
                snapshot = capture_zone_change_replacement_snapshot(session.engine, [(god.object_id, 'battlefield')],
                    destination_controllers={god.object_id: 'A'})
                self.assertEqual(before_snapshot, authoritative_state_hash(session.state))
                self.assertEqual(expected_entry_creature, 'creature' in snapshot.subjects[0].object_types)
                session = self.replay(session, load=True); self.resolve(session)
                current = session.state.cards[god.object_id]
                self.assertEqual(bool(expected_draw), 'creature' in self.current_types(session, god)[0])
                self.assertEqual(len(hands['A']) - 1 + expected_draw, len(session.state.players['A'].zones['hand']))
                for seat in 'BCD':
                    self.assertEqual(hands[seat], set(session.state.players[seat].zones['hand']))
                added = set(session.state.players['A'].zones['hand']) - hands['A']
                self.assertEqual(expected_draw, len(added))
                for object_id in added:
                    reference = session.state.cards[object_id].ref
                    for viewer in 'ABCD':
                        rendered = json.dumps(session.projector._snapshot('pilot:' + viewer), sort_keys=True)
                        if viewer == 'A':
                            self.assertIn(reference, rendered)
                        else:
                            self.assertNotIn(reference, rendered)
                self.replay(session, load=True)

    def test_actual_graveyard_wonder_tracks_owner_land_source_departure_and_replay(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        session = self.session(286101); engine = session.engine
        source = self.add(engine, 'Wonder', seat='B', ref='borrowed-wonder'); source.owner = 'A'
        own = self.add(engine, 'Generic Bound Body', ref='graveyard-grant-recipient')
        foreign = self.add(engine, 'Generic Bound Body', seat='C', ref='foreign-graveyard-grant')
        land = self.add(engine, 'Island', ref='owner-grant-island')
        self.add(engine, 'Island', seat='B', ref='opponent-grant-island')
        private = self.add(engine, 'Generic Bound Growth', seat='D', zone='hand', ref='graveyard-grant-private')
        kill = self.add(engine, 'Murder', zone='hand', ref='graveyard-grant-death')
        return_source = self.add(engine, 'Raise Dead', zone='hand', ref='graveyard-grant-return')
        return_land = self.add(engine, 'Generic Conditional Land Return', zone='hand', ref='graveyard-grant-land-return')
        for number in range(4):self.add(engine, 'Swamp', ref='graveyard-action-mana-' + str(number))
        program = compile_best_available_card_program(self.db, self.db.lookup('Wonder'), semantic_registry=engine.semantics,
            capability_registry=self.registry, capability_profile='commander_review')
        self.assertTrue(bind_card_program_runtime(program, capability_registry=self.registry,
            profile='commander_review')['strict_capability_ready'])
        self.assertNotIn('flying', engine._combat_keywords(own))
        action = self.ready(session, kill, {'B': 2, 'C': 1}); self.checkpoint(session)
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:C', {'action_id': action['id'], 'targets': [source.ref], 'pay': 'auto'}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertTrue(session.act('pilot:A', {'action_id': action['id'], 'targets': [source.ref], 'pay': 'auto'}).ok)
        self.resolve(session); session = self.replay(session, load=True); engine = session.engine
        self.assertEqual('graveyard', session.state.cards[source.object_id].zone)
        self.assertIn('flying', engine._combat_keywords(session.state.cards[own.object_id]))
        self.assertNotIn('flying', engine._combat_keywords(session.state.cards[foreign.object_id]))
        self.assertNotIn(private.ref, json.dumps(session.packet('pilot:A', full=True)))
        timestamp = session.state.cards[source.object_id].zone_timestamp
        actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        action = next(row for row in actions if row.get('card') == return_land.ref)
        self.assertTrue(session.act('pilot:A', {'action_id': action['id'], 'targets': [land.ref], 'pay': 'auto'}).ok)
        self.resolve(session)
        self.assertNotIn('flying', engine._combat_keywords(session.state.cards[own.object_id]))
        self.assertEqual(timestamp, session.state.cards[source.object_id].zone_timestamp)
        self.replay(session, load=True)
        actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        current_land = session.state.cards[land.object_id]
        action = next(row for row in actions if row.get('card') == current_land.ref and row['id'].startswith('play-land:'))
        accepted = session.act('pilot:A', {'action_id': action['id']})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertIn('flying', engine._combat_keywords(session.state.cards[own.object_id]))
        self.assertEqual(timestamp, session.state.cards[source.object_id].zone_timestamp)
        actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        action = next(row for row in actions if row.get('card') == return_source.ref)
        self.assertTrue(session.act('pilot:A', {'action_id': action['id'], 'targets': [source.ref], 'pay': 'auto'}).ok)
        self.resolve(session)
        self.assertEqual('hand', session.state.cards[source.object_id].zone)
        self.assertNotIn('flying', engine._combat_keywords(session.state.cards[own.object_id]))
        self.replay(session, load=True)
    def test_original_doc_ock_graveyard_count_gates_setting_at_earlier_layers(self):
        from quorune.continuous_effect_model import Layer
        session = self.session(285110); engine = session.engine
        source = self.add(engine, 'Doc Ock, Sinister Scientist', ref='graveyard-setting-source')
        other = self.add(engine, 'Doc Ock, Sinister Scientist', seat='B', ref='same-name-other-source')
        for number in range(8):self.add(engine, 'Generic Bound Plains', zone='graveyard', ref='setting-grave-' + str(number))
        engine.state.active_player = 'A'
        full = engine._effective_card_data(source)
        self.assertEqual((8, 8), tuple(engine._numeric_stat(source.object_id, f) for f in ('power', 'toughness')))
        self.assertNotEqual((8, 8), tuple(engine._numeric_stat(other.object_id, f) for f in ('power', 'toughness')))
        # The same setting condition can be collected at a type-only boundary
        # without recursively evaluating battlefield characteristic predicates.
        data = engine._effective_card_data(source, maximum_layer=Layer.TYPE)
        self.assertEqual(full['type_line'], data['type_line'])
        source.phased_out = True
        self.assertNotEqual((8, 8), tuple(engine._numeric_stat(source.object_id, f) for f in ('power', 'toughness')))
        source.phased_out = False
        self.assertEqual((8, 8), tuple(engine._numeric_stat(source.object_id, f) for f in ('power', 'toughness')))

    def test_actual_original_conditional_settings_cast_turn_control_counters_and_replay(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program

        cases = (
            ('Snowmelt Stag', {'U': 1, 'C': 3}, (5, 2), (2, 5)),
            ('Circle of the Moon Druid', {'G': 1, 'C': 2}, (4, 2), (2, 4)),
            ('Warden of the Wall', {'C': 3}, (None, None), (2, 3)),
        )
        for index, (name, mana, own_stats, other_stats) in enumerate(cases):
            with self.subTest(name=name):
                session = self.session(285100 + index); engine = session.engine
                source = self.add(engine, name, zone='hand', ref='original-conditional-setting')
                counter = self.add(engine, 'Generic Setting Counter Spell', zone='hand', ref='conditional-setting-counter')
                snake = self.add(engine, 'Snakeform', zone='hand', ref='conditional-setting-removal')
                for number in range(5):self.add(engine, 'Forest', ref='conditional-counter-mana-' + str(number))
                private = self.add(engine, 'Generic Bound Growth', seat='C', zone='hand', ref='private-setting-hand')
                program = compile_best_available_card_program(self.db, self.db.lookup(name), semantic_registry=engine.semantics,
                    capability_registry=self.registry, capability_profile='commander_review')
                self.assertTrue(bind_card_program_runtime(program, capability_registry=self.registry,
                    profile='commander_review')['strict_capability_ready'])
                action = self.ready(session, source, mana); self.checkpoint(session)
                before = authoritative_state_hash(session.state)
                self.assertFalse(session.act('pilot:C', {'action_id': action['id'], 'pay': 'auto'}).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                accepted = session.act('pilot:A', {'action_id': action['id'], 'pay': 'auto'})
                self.assertTrue(accepted.ok, accepted.summary); self.resolve(session)
                session = self.replay(session, load=True); engine = session.engine
                body = session.state.cards[source.object_id]
                def stats():
                    data = engine._effective_card_data(body)
                    if 'creature' not in engine._type_parts(data['type_line'])[0]:
                        return (None, None)
                    return tuple(engine._numeric_stat(body.object_id, field) for field in ('power', 'toughness'))
                self.assertEqual(own_stats, stats())
                for seat in 'ABD':self.assertNotIn(private.ref, json.dumps(session.packet('pilot:' + seat, full=True)))
                # A read-only condition contrast; restore before recording actions.
                engine.state.active_player = 'B'
                self.assertEqual(other_stats, stats())
                engine.state.active_player = 'A'
                self.assertEqual(own_stats, stats())
                if index < 2:
                    actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
                    action = next(row for row in actions if row.get('card') == counter.ref)
                    accepted = session.act('pilot:A', {'action_id': action['id'], 'targets': [body.ref], 'pay': 'auto'})
                    self.assertTrue(accepted.ok, accepted.summary); self.resolve(session)
                    self.assertEqual(tuple(v + 1 for v in own_stats), stats())
                    actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
                    action = next(row for row in actions if row.get('card') == snake.ref)
                    accepted = session.act('pilot:A', {'action_id': action['id'], 'targets': [body.ref], 'pay': 'auto'})
                    self.assertTrue(accepted.ok, accepted.summary); self.resolve(session)
                    self.assertEqual((2, 2), stats())
                    self.assertEqual({'snake'}, engine._type_parts(engine._effective_card_data(body)['type_line'])[1])
                self.replay(session, load=True)
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'settings.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/static-characteristic-setting-cards.json',
            ROOT/'tests/fixtures/owned-commander-setting-cards.json',
            ROOT/'tests/fixtures/event-player-subject-cards.json',
            ROOT/'tests/fixtures/conditional-exile-cards.json',ROOT/'tests/fixtures/scryfall-exact-lists.json'],path)
        finish_bound_native_database(cls, path, deck_name='Static setting witness')
    tearDownClass = native_database_teardown()

    def test_actual_ensoul_offer_animation_counters_source_departure_and_replay(self):
        session=self.session(284001);engine=session.engine
        body=self.add(engine,'Generic Setting Artifact',seat='B');body.counters['+1/+1']=2
        aura=self.add(engine,'Ensoul Artifact',zone='hand')
        spell=self.add(engine,'Generic Setting Bounce',zone='hand')
        private=self.add(engine,'Generic Bound Growth',seat='C',zone='hand',ref='private-setting-c')
        nonartifact=self.add(engine,'Generic Bound Body',seat='B',ref='nonartifact-body')
        action=self.ready(session,aura,{'U':2,'C':1})
        self.assertIn(body.ref,action['target_schema']['legal_refs'])
        self.assertNotIn(nonartifact.ref,action['target_schema']['legal_refs'])
        self.assertNotIn(private.ref,str(session.packet('pilot:B',full=True)))
        self.checkpoint(session);before=authoritative_state_hash(session.state)
        rejected=session.act('pilot:C',{'action_id':action['id'],'targets':[body.ref],'pay':'auto'})
        self.assertFalse(rejected.ok);self.assertEqual(before,authoritative_state_hash(session.state))
        rejected=session.act('pilot:A',{'action_id':action['id'],'targets':[nonartifact.ref],'pay':'auto'})
        self.assertFalse(rejected.ok);self.assertEqual(before,authoritative_state_hash(session.state))
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[body.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
        body=session.state.cards[body.object_id];aura=session.state.cards[aura.object_id]
        data=engine._effective_card_data(body)
        self.assertEqual({'artifact','creature'},engine._type_parts(data['type_line'])[0])
        self.assertEqual((7,7),(engine._numeric_stat(body.object_id,'power'),engine._numeric_stat(body.object_id,'toughness')))
        self.assertEqual(aura.object_id,body.attachments[0])
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        bounce=next(row for row in actions if row.get('card')==spell.ref)
        accepted=session.act('pilot:A',{'action_id':bounce['id'],'targets':[aura.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
        self.assertEqual({'artifact'},engine._type_parts(engine._effective_card_data(body)['type_line'])[0])
        self.replay(session,load=True)

    def test_actual_kudo_changes_other_creatures_across_controllers_with_replay(self):
        session=self.session(284002);engine=session.engine
        source=self.add(engine,'Kudo, King Among Bears',zone='hand')
        body=self.add(engine,'Generic Setting Large Body',seat='B');body.counters['+1/+1']=2
        action=self.ready(session,source,{'G':1,'W':1});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
        self.assertEqual((4,4),(engine._numeric_stat(body.object_id,'power'),engine._numeric_stat(body.object_id,'toughness')))
        self.assertEqual((2,2),(engine._numeric_stat(source.object_id,'power'),engine._numeric_stat(source.object_id,'toughness')))
        self.assertIn('bear',engine._type_parts(engine._effective_card_data(body)['type_line'])[1])
        self.replay(session,load=True)

    def test_static_setting_source_removal_and_ability_order_use_current_layers(self):
        session=self.session(284003);engine=session.engine
        body=self.add(engine,'Generic Setting Large Body',seat='B');body.counters['+1/+1']=2
        source=self.add(engine,'Humility',zone='hand')
        spell=self.add(engine,'Generic Setting Bounce',zone='hand')
        action=self.ready(session,source,{'W':2,'C':2});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
        data=engine._effective_card_data(body)
        self.assertEqual((3,3),(engine._numeric_stat(body.object_id,'power'),engine._numeric_stat(body.object_id,'toughness')))
        self.assertNotIn('flying',tuple(k.lower() for k in data['keywords']))
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        bounce=next(row for row in actions if row.get('card')==spell.ref)
        accepted=session.act('pilot:A',{'action_id':bounce['id'],'targets':[source.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
        data=engine._effective_card_data(body)
        self.assertEqual((8,9),(engine._numeric_stat(body.object_id,'power'),engine._numeric_stat(body.object_id,'toughness')))
        self.assertIn('flying',tuple(k.lower() for k in data['keywords']))
        self.replay(session,load=True)

    def test_actual_deep_freeze_keeps_original_types_and_own_defender(self):
        session=self.session(284004);engine=session.engine
        body=self.add(engine,'Generic Setting Large Body',seat='B');body.counters['+1/+1']=2
        aura=self.add(engine,'Deep Freeze',zone='hand')
        action=self.ready(session,aura,{'U':1,'C':2});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[body.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
        data=engine._effective_card_data(body)
        self.assertEqual((2,6),(engine._numeric_stat(body.object_id,'power'),engine._numeric_stat(body.object_id,'toughness')))
        types,subtypes,_=engine._type_parts(data['type_line'])
        self.assertEqual({'artifact','creature'},types)
        self.assertEqual({'construct','wall'},subtypes)
        self.assertIn('U',data['colors'])
        self.assertEqual({'defender'},{k.lower() for k in data['keywords']})
        self.replay(session,load=True)

    def test_static_setting_started_effect_continues_when_source_loses_ability(self):
        session=self.session(284005);engine=session.engine
        source=self.add(engine,'Humility')
        body=self.add(engine,'Generic Setting Large Body',seat='B')
        spell=self.add(engine,'Generic Setting Animation',zone='hand')
        action=self.ready(session,spell,{});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[source.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
        self.assertIn('creature',engine._type_parts(engine._effective_card_data(source)['type_line'])[0])
        self.assertEqual((1,1),(engine._numeric_stat(body.object_id,'power'),engine._numeric_stat(body.object_id,'toughness')))
        self.assertNotIn('flying',{k.lower() for k in engine._effective_card_data(body)['keywords']})
        self.replay(session,load=True)

    def test_static_setting_color_timestamps_and_source_departure_replay(self):
        for first,second,expected in (('Darkest Hour','Thran Lens',set()),('Thran Lens','Darkest Hour',{'B'})):
            with self.subTest(first=first):
                session=self.session(284006 if first=='Darkest Hour' else 284007);engine=session.engine
                body=self.add(engine,'Generic Setting Large Body',seat='B')
                earlier=self.add(engine,first)
                earlier.zone_timestamp=0
                later=self.add(engine,second,zone='hand')
                bounce=self.add(engine,'Generic Setting Bounce',zone='hand')
                action=self.ready(session,later,{'B':1,'C':2});self.checkpoint(session)
                accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'})
                self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
                self.assertEqual(expected,set(engine._effective_card_data(body)['colors']))
                self.assertEqual(set(),set(engine._copyable_characteristics(body)['colors']))
                actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
                action=next(row for row in actions if row.get('card')==bounce.ref)
                accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[later.ref],'pay':'auto'})
                self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
                self.assertEqual({'B'} if first=='Darkest Hour' else set(),set(engine._effective_card_data(body)['colors']))
                self.replay(session,load=True)

    def test_static_setting_older_removal_and_newer_grant_follow_timestamp_order(self):
        for removal_first in (True,False):
            with self.subTest(removal_first=removal_first):
                session=self.session(284008 if removal_first else 284009);engine=session.engine
                body=self.add(engine,'Generic Setting Large Body',seat='B')
                humility=self.add(engine,'Humility',zone='battlefield' if removal_first else 'hand')
                if removal_first:humility.zone_timestamp=0
                flight=self.add(engine,'Generic Setting Flight',zone='hand')
                action=self.ready(session,flight,{'W':2,'C':2});self.checkpoint(session)
                accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[body.ref],'pay':'auto'})
                self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
                self.assertIn('flying',{k.lower() for k in engine._effective_card_data(body)['keywords']})
                if not removal_first:
                    actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
                    cast=next(row for row in actions if row.get('card')==humility.ref)
                    accepted=session.act('pilot:A',{'action_id':cast['id'],'pay':'auto'})
                    self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
                    self.assertNotIn('flying',{k.lower() for k in engine._effective_card_data(body)['keywords']})
                self.replay(session,load=True)

    def test_actual_equipment_setting_tracks_reciprocal_recipient_and_reequip(self):
        session=self.session(284010);engine=session.engine
        first=self.add(engine,'Generic Setting Large Body',ref='first')
        second=self.add(engine,'Generic Setting Large Body',ref='second')
        source=self.add(engine,'Angelic Armaments')
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs import bind_card_program_runtime
        program=compile_best_available_card_program(self.db,self.db.lookup('Angelic Armaments'),semantic_registry=engine.semantics,
            capability_registry=self.registry,capability_profile='commander_review')
        self.assertTrue(bind_card_program_runtime(program,capability_registry=self.registry,profile='commander_review')['strict_capability_ready'])
        engine.state.started=True;engine.state.active_player='A';engine.state.phase='precombat_main';engine.state.step='main'
        engine.state.players['A'].mana_pool.update({'C':8});engine._grant_priority('A');engine.pump()
        action=next(row for row in session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if row.get('source')==source.ref)
        self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[first.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
        self.assertEqual((8,9),(engine._numeric_stat(first.object_id,'power'),engine._numeric_stat(first.object_id,'toughness')))
        self.assertEqual({'construct','angel'},engine._type_parts(engine._effective_card_data(first)['type_line'])[1])
        self.assertIn('W',engine._effective_card_data(first)['colors'])
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        action=next(row for row in actions if row.get('source')==source.ref)
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[second.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
        self.assertEqual((6,7),(engine._numeric_stat(first.object_id,'power'),engine._numeric_stat(first.object_id,'toughness')))
        self.assertEqual((8,9),(engine._numeric_stat(second.object_id,'power'),engine._numeric_stat(second.object_id,'toughness')))
        self.assertEqual(second.object_id,source.attached_to)
        self.replay(session,load=True)

    def test_actual_counter_qualified_static_set_distinguishes_controller_and_enemy(self):
        session=self.session(284011);engine=session.engine
        marked=self.add(engine,'Generic Setting Large Body',ref='own-marked');marked.counters['+1/+1']=1
        unmarked=self.add(engine,'Generic Setting Large Body',ref='own-unmarked')
        enemy=self.add(engine,'Generic Setting Large Body',seat='B',ref='enemy-marked');enemy.counters['+1/+1']=1
        source=self.add(engine,"Sigarda's Summons",zone='hand')
        action=self.ready(session,source,{'W':2,'C':4});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
        self.assertEqual((5,5),(engine._numeric_stat(marked.object_id,'power'),engine._numeric_stat(marked.object_id,'toughness')))
        self.assertEqual((6,7),(engine._numeric_stat(unmarked.object_id,'power'),engine._numeric_stat(unmarked.object_id,'toughness')))
        self.assertEqual((7,8),(engine._numeric_stat(enemy.object_id,'power'),engine._numeric_stat(enemy.object_id,'toughness')))
        self.assertIn('angel',engine._type_parts(engine._effective_card_data(marked)['type_line'])[1])
        self.assertNotIn('angel',engine._type_parts(engine._effective_card_data(enemy)['type_line'])[1])
        self.replay(session,load=True)

    def test_static_setting_mutant_is_killed(self):
        from quorune.semantic_runtime import fixed_characteristic_settings as owner
        original=owner.fixed_characteristic_effects
        def omitted(node,context,*,common):
            return tuple(effect for effect in original(node,context,common=common) if effect.sublayer!='7b')
        with patch.object(owner,'fixed_characteristic_effects',side_effect=omitted):
            with self.assertRaises(AssertionError):self.test_actual_kudo_changes_other_creatures_across_controllers_with_replay()


_LIVE_FIELDS = {"faces": [], "layout": "normal", "loyalty": None, "defense": None}
_LIVE_LEGALITIES = {
    "alchemy": "legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
    "duel": "legal", "future": "legal", "gladiator": "legal", "historic": "legal", "legacy": "legal",
    "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal", "pauper": "legal",
    "paupercommander": "legal", "pioneer": "legal", "predh": "not_legal", "premodern": "not_legal",
    "standard": "legal", "standardbrawl": "legal", "timeless": "legal", "tlr": "legal", "vintage": "legal",
}
_ANIMATION_RULING = {"oracle_id": "0fd27f59-36ec-4235-8e1f-4a4a14972f4a", "published_at": "2013-07-01", "source": "wotc"}
_LIVE_SETTING_FIXTURE = {
    "schema_version": 1,
    "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
    "cards": [
        {
            **_LIVE_FIELDS, "name": "Awaken the Ancient", "oracle_id": "0fd27f59-36ec-4235-8e1f-4a4a14972f4a",
            "type_line": "Enchantment — Aura", "mana_cost": "{1}{R}{R}{R}", "cmc": 4.0,
            "oracle_text": ("Enchant Mountain\nEnchanted Mountain is a 7/7 red Giant creature with haste. "
                            "It's still a land."),
            "power": None, "toughness": None, "colors": ["R"], "color_identity": ["R"],
            "keywords": ["Enchant"], "produced_mana": [], "released_at": "2013-07-19",
            "legalities": {
                "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal", "competitivebrawl": "not_legal",
                "duel": "legal", "future": "not_legal", "gladiator": "not_legal", "historic": "not_legal",
                "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "not_legal", "paupercommander": "not_legal", "penny": "legal", "pioneer": "legal",
                "predh": "not_legal", "premodern": "not_legal", "standard": "not_legal",
                "standardbrawl": "not_legal", "timeless": "not_legal", "tlr": "not_legal", "vintage": "legal",
            },
        },
        {
            **_LIVE_FIELDS, "name": "Undercover Skrull", "oracle_id": "33b1379f-b329-42cd-92ed-4811d44ed8dd",
            "type_line": "Creature — Skrull Shapeshifter Villain", "mana_cost": "{1}{G}", "cmc": 2.0,
            "oracle_text": ("As long as there are two or more creature cards in your graveyard, this creature "
                            "gets +2/+2 and is all creature types.\n{T}: Add one mana of any color."),
            "power": "1", "toughness": "1", "colors": ["G"], "color_identity": ["G"],
            "keywords": [], "produced_mana": ["B", "G", "R", "U", "W"], "released_at": "2026-06-26",
            "legalities": {**_LIVE_LEGALITIES, "penny": "not_legal"},
        },
        {
            **_LIVE_FIELDS, "name": "Midnight Mangler", "oracle_id": "c9f8651a-4118-4d80-902e-60473e81d3a9",
            "type_line": "Artifact — Vehicle", "mana_cost": "{1}{U}", "cmc": 2.0,
            "oracle_text": ("During turns other than yours, this Vehicle is an artifact creature.\n"
                            "Crew 2 (Tap any number of creatures you control with total power 2 or more: "
                            "This Vehicle becomes an artifact creature until end of turn.)"),
            "power": "3", "toughness": "3", "colors": ["U"], "color_identity": ["U"],
            "keywords": ["Crew"], "produced_mana": [], "released_at": "2025-02-14",
            "legalities": {**_LIVE_LEGALITIES, "penny": "legal"},
        },
    ],
    "rulings": [
        {**_ANIMATION_RULING, "comment": (
            "Awaken the Ancient can enchant any land with the subtype Mountain, not just one named Mountain.")},
        {**_ANIMATION_RULING, "comment": (
            "Copies of the enchanted Mountain won't be 7/7 red Giant creatures with haste. For example, if "
            "Awaken the Ancient is enchanting a basic Mountain, a copy of that creature would just be a basic Mountain.")},
        {**_ANIMATION_RULING, "comment": (
            "If the enchanted Mountain stops being a Mountain for any reason, Awaken the Ancient will be put "
            "into its owner's graveyard as a state-based action.")},
        {**_ANIMATION_RULING, "comment": (
            "The enchanted Mountain retains any other types or subtypes it may have. You can still tap it to "
            "add {R}. It can be affected by anything that affects either a land or a creature.")},
        {**_ANIMATION_RULING, "comment": (
            "This doesn't count as a creature entering the battlefield. The Mountain was already on the "
            "battlefield; it only changed types.")},
    ],
}


class LiveTypeSettingTests(InheritedNativeFixture, unittest.TestCase):
    """Follow an existing land, a changing graveyard count and a Vehicle's current controller."""

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "live-settings.json"
        fixture.write_text(json.dumps(_LIVE_SETTING_FIXTURE), encoding="utf-8")
        fixtures = ROOT / "tests/fixtures"
        support = [
            write_fixture_card_subset(fixtures, folder, name, cards)
            for name, cards in (
                ("target-player-query-amount-cards.json",
                 {"Island", "Mountain", "Swamp", "Steam Vents", "Spreading Seas", "Memnite"}),
                ("activated-self-transform-cards.json", {"Cremate", "Word of Seizing"}),
                ("counter-prohibition-cards.json", {"Clone"}),
                ("announced-populate-cards.json", {"Soul Warden"}),
                ("recipient-control-cards.json", {"Donate"}),
            )
        ]
        database = folder / "live-settings.sqlite3"
        build_fixture_database([fixture, fixtures / "bound-effect-program-cards.json", *support], database)
        finish_bound_native_database(cls, database, deck_name="Live type settings")

    def test_complete_sources_bind_the_setting_and_each_printed_sibling(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.continuous_effect_model import Layer
        from quorune.semantic_runtime.continuous_components import default_continuous_effect_component_registry

        game = self.session(718801)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        settings = default_continuous_effect_component_registry()
        owner = "continuous.characteristics.fixed_public_setting"
        for original in _LIVE_SETTING_FIXTURE["cards"]:
            name = original["name"]
            with self.subTest(name=name):
                record = self.db.lookup(name, fuzzy=False)
                self.assertEqual(original["oracle_id"], record.oracle_id)
                self.assertEqual(original["oracle_text"], record.oracle_text)
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertEqual((), ir.material_residuals)
                face, = ir.faces
                node, = (n for n in face.nodes if owner in n.capability_dependencies)
                sibling, = (n for n in face.nodes if n is not node)
                self.assertEqual(node.text, record.oracle_text[node.span.start:node.span.end])
                descriptor, = node.handlers
                self.assertEqual(Layer.TYPE, settings.source_component_layer(descriptor))
                modifier = descriptor["modifier"]
                if name == "Awaken the Ancient":
                    self.assertEqual("Enchant Mountain", sibling.text)
                    self.assertIn("attachment.aura.typed_restriction", sibling.capability_dependencies)
                    self.assertEqual("attached", descriptor["target"]["kind"])
                    self.assertEqual(["Haste"], modifier["add_abilities"])
                    self.assertEqual((7, 7), (modifier["base_power"], modifier["base_toughness"]))
                elif name == "Undercover Skrull":
                    self.assertIn("mana.activated.fixed_output", sibling.capability_dependencies)
                    self.assertEqual((2, 2), (modifier["power"], modifier["toughness"]))
                    operation, = modifier["type_operations"]
                    self.assertEqual(("add_types", "subtypes"), (operation["op"], operation["field"]))
                    self.assertEqual(sorted(s.title() for s in CREATURE_SUBTYPES), operation["values"])
                    self.assertEqual("query_count_at_least", descriptor["source_condition"]["kind"])
                else:
                    self.assertIn("activation.crew.fixed_power", sibling.capability_dependencies)
                    self.assertEqual(2, sibling.cost["crew"])
                    self.assertEqual("other_turn", descriptor["source_condition"]["kind"])
                    self.assertIsNone(modifier["base_power"])
                    self.assertEqual([{"op": "add_types", "field": "card_types", "values": ["Artifact", "Creature"]}],
                                     modifier["type_operations"])
                card = self.add(game.engine, name, zone="hand")
                self.assert_closed(game, card)
                program, = (p for p in game.engine.semantics.programs_for_oracle(card.oracle_id)
                            if owner in p.capability_dependencies)
                deps = tuple(d for d in program.capability_dependencies if d != owner)
                stripped = replace(program, capability_dependencies=deps,
                                   capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
                self.assertFalse(bind_semantic_program_runtime(
                    stripped, capability_registry=self.registry, profile="commander_review")["strict"])
                changed = replace(record, oracle_text=record.oracle_text.replace(node.text, node.text + " Rewrite history."))
                self.assertTrue(compile_oracle_card(changed, **options).material_residuals)

    def test_battlefield_dependent_type_gates_and_unowned_settings_stay_closed(self):
        for text in (
            "As long as you control two or more creatures, this creature gets +2/+2 and is all creature types.",
            "As long as you control three or more artifacts, this Vehicle is an artifact creature.",
            "During turns other than yours, this Vehicle is an artifact creature until end of turn.",
            "During your turn, this creature gets +X/+X and is all creature types.",
            "As long as there are two or more lands in your graveyard, this creature gets +2/+2 and is all creature types.",
            "All creatures are every creature type.",
            "Enchanted Desert is a 7/7 red Giant creature with haste. It's still a land.",
            "Enchanted Mountain is a 7/7 red Giant creature with haste. It's still a land. Draw a card.",
        ):
            self.assertIsNone(fixed_characteristic_setting_handler(text, source_name="Setting Witness"), text)

    def _game(self, seed):
        game = self.session(seed)
        self.add(game.engine, "Generic Bound Growth", seat="D", zone="hand", ref="live-setting-private")
        return game

    def _lands(self, game, seat, name, count):
        for index in range(count):
            self.add(game.engine, name, seat=seat, ref=f"payment-{seat}-{name}-{index}")

    def _reload(self, game):
        loaded = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(loaded.state))
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertEqual(viewer == "pilot:D", "live-setting-private" in json.dumps(loaded.packet(viewer, full=True)))
        return loaded

    def _parts(self, game, source):
        data = game.engine._effective_card_data(game.state.cards[source.object_id])
        return game.engine._type_parts(data["type_line"])

    def _stats(self, game, source):
        return tuple(game.engine._numeric_stat(source.object_id, stat) for stat in ("power", "toughness"))

    def _activation(self, game, seat, source, *, ability=None):
        self.priority(game, seat)
        prefix = "activate:" + game.state.cards[source.object_id].ref + ":"
        actions = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        match, = (row for row in actions if row["id"].startswith(prefix)
                  and (ability is None or row["id"] == prefix + ability))
        return match

    def test_nonbasic_mountain_retains_mana_and_type_until_losing_mountain(self):
        game = self._game(718802)
        aura = self.add(game.engine, "Awaken the Ancient", zone="hand")
        seas = self.add(game.engine, "Spreading Seas", zone="hand")
        land = self.add(game.engine, "Steam Vents", seat="B")
        invalid = self.add(game.engine, "Island", seat="B")
        watcher = self.add(game.engine, "Soul Warden", seat="C")
        self._lands(game, "A", "Mountain", 4)
        self._lands(game, "A", "Island", 2)
        original = land.logical_object_id
        scenario.prepare_checkpoint(self, game, aura, seas, watcher)
        offer = self.action(game, "A", aura)
        self.assertIn(land.ref, offer["target_schema"]["legal_refs"])
        self.assertNotIn(invalid.ref, offer["target_schema"]["legal_refs"])
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:A", {"action_id": offer["id"], "targets": [invalid.ref], "pay": "auto"})
        self.cast_for(game, "A", aura, [land.ref])
        self.assertIsNone(self.resolve(game))
        game = self._reload(game)
        current = game.state.cards[land.object_id]
        self.assertEqual(original, current.logical_object_id)
        self.assertEqual(land.object_id, game.state.cards[aura.object_id].attached_to)
        self.assertEqual(40, game.state.players["C"].life)
        self.assertEqual(({"land", "creature"}, {"island", "mountain", "giant"}, set()), self._parts(game, land))
        self.assertEqual((7, 7), self._stats(game, land))
        self.assertEqual({"R"}, set(game.engine._effective_card_data(current)["colors"]))
        self.assertIn("haste", game.engine._combat_keywords(current))
        mana = self._activation(game, "B", land, ability="intrinsic_mountain")
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": mana["id"]})
        self.assertTrue(game.state.cards[land.object_id].tapped)
        self.assertEqual(1, game.state.players["B"].mana_pool["R"])
        self.cast_for(game, "A", seas, [land.ref])
        self.assertIsNone(self.resolve(game))
        game = self._reload(game)
        self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
        self.assertEqual(({"land"}, {"island"}, set()), self._parts(game, land))
        self.assertEqual(land.object_id, game.state.cards[seas.object_id].attached_to)

    def test_a_creature_copy_of_the_animated_mountain_is_only_a_basic_land(self):
        game = self._game(718803)
        aura = self.add(game.engine, "Awaken the Ancient", zone="hand")
        clone = self.add(game.engine, "Clone", zone="hand")
        land = self.add(game.engine, "Mountain", seat="B", ref="animated-mountain")
        self._lands(game, "A", "Mountain", 4)
        self._lands(game, "A", "Island", 4)
        scenario.prepare_checkpoint(self, game, aura, clone)
        self.cast_for(game, "A", aura, [land.ref])
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "A", clone)
        self.assertEqual("replacement.order", self.resolve(game).kind)
        game = self._reload(game)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        copy = next(choice for choice in options if land.ref in choice["id"] and not choice["id"].startswith("decline:"))
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "replacement": copy["id"]})
        self.assertIsNone(self.resolve(game))
        game = self._reload(game)
        copied = game.state.cards[clone.object_id]
        self.assertEqual("battlefield", copied.zone)
        self.assertEqual(({"land"}, {"mountain"}, {"basic"}), self._parts(game, copied))
        self.assertFalse(game.engine._effective_card_data(copied)["colors"])
        self.assertNotIn("haste", game.engine._combat_keywords(copied))
        self.assertEqual((7, 7), self._stats(game, land))

    def test_graveyard_threshold_tracks_creature_cards_and_the_new_controller_and_keeps_mana(self):
        game = self._game(718804)
        creature = self.add(game.engine, "Undercover Skrull", zone="hand")
        grave = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="first-grave-creature")
        self.add(game.engine, "Swamp", zone="graveyard", ref="not-a-creature-card")
        for i in range(2):
            self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard", ref=f"other-grave-{i}")
        victim = self.add(game.engine, "Generic Bound Body")
        remove = self.add(game.engine, "Murder", zone="hand")
        exile = self.add(game.engine, "Cremate", seat="C", zone="hand")
        steal = self.add(game.engine, "Word of Seizing", seat="B", zone="hand")
        self._lands(game, "A", "Forest", 2)
        self._lands(game, "A", "Swamp", 3)
        self._lands(game, "C", "Swamp", 1)
        self._lands(game, "B", "Mountain", 5)
        scenario.prepare_checkpoint(self, game, creature, remove, exile, steal)
        self.cast_for(game, "A", creature)
        self.assertIsNone(self.resolve(game))
        printed = {"skrull", "shapeshifter", "villain"}
        self.assertEqual(printed, self._parts(game, creature)[1])
        self.assertEqual((1, 1), self._stats(game, creature))
        self.cast_for(game, "A", remove, [victim.ref])
        self.assertIsNone(self.resolve(game))
        game = self._reload(game)
        self.assertLessEqual(CREATURE_SUBTYPES, self._parts(game, creature)[1])
        self.assertEqual((3, 3), self._stats(game, creature))
        self.cast_for(game, "C", exile, [grave.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(printed, self._parts(game, creature)[1])
        self.assertEqual((1, 1), self._stats(game, creature))
        self.cast_for(game, "B", steal, [creature.ref])
        self.assertIsNone(self.resolve(game))
        game = self._reload(game)
        self.assertEqual("B", game.state.cards[creature.object_id].controller)
        self.assertEqual((3, 3), self._stats(game, creature))
        self.assertLessEqual(CREATURE_SUBTYPES, self._parts(game, creature)[1])
        offer = self._activation(game, "B", creature)
        options = offer["choice_schema"]["mana_output"]["options"]
        self.assertEqual({frozenset({(color, 1)}) for color in "WUBRG"},
                         {frozenset(option["value"].items()) for option in options})
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:B", {"action_id": offer["id"], "mana_output": {"C": 1}})
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": offer["id"], "mana_output": {"U": 1}})
        self.assertEqual(1, game.state.players["B"].mana_pool["U"])
        self.assertTrue(game.state.cards[creature.object_id].tapped)
        self._reload(game)

    def test_vehicle_uses_current_controllers_turn_and_independent_crew_two_payment(self):
        game = self._game(718805)
        vehicle = self.add(game.engine, "Midnight Mangler", zone="hand")
        donate = self.add(game.engine, "Donate", zone="hand")
        small = self.add(game.engine, "Memnite", seat="B")
        pilot = self.add(game.engine, "Grizzly Bears", seat="B")
        self._lands(game, "A", "Island", 5)
        scenario.prepare_checkpoint(self, game, vehicle, donate)
        self.cast_for(game, "A", vehicle)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(({"artifact"}, {"vehicle"}, set()), self._parts(game, vehicle))
        self.cast_for(game, "A", donate, ["B", vehicle.ref])
        self.assertIsNone(self.resolve(game))
        game = self._reload(game)
        self.assertEqual("B", game.state.cards[vehicle.object_id].controller)
        self.assertEqual(({"artifact", "creature"}, {"vehicle"}, set()), self._parts(game, vehicle))
        self.assertEqual((3, 3), self._stats(game, vehicle))
        self.until(game, lambda g: g.state.active_player == "B" and g.state.step == "upkeep")
        self.assertEqual(({"artifact"}, {"vehicle"}, set()), self._parts(game, vehicle))
        action = self._activation(game, "B", vehicle)
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:B", {"action_id": action["id"], "cost_cards": [small.ref]})
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": action["id"], "cost_cards": [pilot.ref]})
        self.assertEqual(2, game.state.stack[-1].context["crew"]["threshold"])
        self.assertTrue(game.state.cards[pilot.object_id].tapped)
        self.assertFalse(game.state.cards[small.object_id].tapped)
        self.assertNotIn("creature", self._parts(game, vehicle)[0])
        game = self._reload(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(({"artifact", "creature"}, {"vehicle"}, set()), self._parts(game, vehicle))
        self.assertEqual((3, 3), self._stats(game, vehicle))
        self._reload(game)


class AdditiveSnowSettingTests(InheritedNativeFixture, unittest.TestCase):
    """CR 205.4, 613.1d and 107.4h. Snow is a supertype of the live mana source."""

    _game = LiveTypeSettingTests._game
    _lands = LiveTypeSettingTests._lands
    _reload = LiveTypeSettingTests._reload
    _parts = LiveTypeSettingTests._parts
    _stats = LiveTypeSettingTests._stats
    _activation = LiveTypeSettingTests._activation

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        root = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        frost = "2013df0b-9e8c-4dbf-87b2-0dec983266fa"
        owl = "3c0f7c4d-ac93-4a58-a87f-bf694c709624"
        common = {"layout": "normal", "loyalty": None, "defense": None, "faces": []}
        legalities = {
            "alchemy": "not_legal", "commander": "legal", "duel": "legal", "future": "not_legal",
            "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
            "premodern": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal", "vintage": "legal",
        }
        cards = [
            {
                **common, "oracle_id": frost, "name": "Glittering Frost", "type_line": "Snow Enchantment — Aura",
                "mana_cost": "{2}{G}", "cmc": 3.0, "power": None, "toughness": None, "released_at": "2021-02-05",
                "colors": ["G"], "color_identity": ["G"], "keywords": ["Enchant"], "produced_mana": ["B", "G", "R", "U", "W"],
                "legalities": {
                    **legalities, "brawl": "legal", "competitivebrawl": "legal", "gladiator": "legal",
                    "historic": "legal", "pauper": "legal", "paupercommander": "legal", "penny": "not_legal",
                    "pioneer": "legal", "predh": "not_legal", "timeless": "legal", "tlr": "legal",
                },
                "oracle_text": (
                    "Enchant land\nEnchanted land is snow.\nWhenever enchanted land is tapped for mana, "
                    "its controller adds an additional one mana of any color."
                ),
            },
            {
                **common, "oracle_id": owl, "name": "Rimefeather Owl", "type_line": "Snow Creature — Bird",
                "mana_cost": "{5}{U}{U}", "cmc": 7.0, "power": "*", "toughness": "*", "released_at": "2006-07-21",
                "colors": ["U"], "color_identity": ["U"], "keywords": ["Flying"], "produced_mana": [],
                "legalities": {
                    **legalities, "brawl": "not_legal", "competitivebrawl": "not_legal", "gladiator": "not_legal",
                    "historic": "not_legal", "pauper": "not_legal", "paupercommander": "not_legal", "penny": "legal",
                    "pioneer": "not_legal", "predh": "legal", "timeless": "not_legal", "tlr": "not_legal",
                },
                "oracle_text": (
                    "Flying\nRimefeather Owl's power and toughness are each equal to the number of snow permanents "
                    "on the battlefield.\n{1}{S}: Put an ice counter on target permanent.\n"
                    "Permanents with ice counters on them are snow."
                ),
            },
        ]
        rulings = [
            {
                "oracle_id": frost, "published_at": "2021-02-05", "source": "wotc",
                "comment": (
                    "Snow is a supertype, not a card type. It has no rules meaning or function by itself, but "
                    "spells and abilities may refer to it."
                ),
            },
            {
                "oracle_id": frost, "published_at": "2021-02-05", "source": "wotc",
                "comment": (
                    "Snow isn’t a type of mana. If an effect says you may spend mana as though it were any type, "
                    "you can’t pay for {S} using mana that wasn’t produced by a snow source."
                ),
            },
            {
                "oracle_id": frost, "published_at": "2021-02-05", "source": "wotc",
                "comment": (
                    "Some cards have additional effects for each {S} spent to cast them. You can cast these "
                    "spells even if you don’t spend any snow mana to cast them; their additional effects simply "
                    "won’t do anything."
                ),
            },
            {
                "oracle_id": frost, "published_at": "2021-02-05", "source": "wotc",
                "comment": (
                    "The Kaldheim set doesn’t have any cards with mana costs that include {S}, but some previous "
                    "sets do. If an effect says such a spell costs {1} less to cast, that reduction doesn’t "
                    "apply to any {S} costs. This is also true for activated abilities that include {S} in their "
                    "activation costs and effects that reduce those costs."
                ),
            },
            {
                "oracle_id": frost, "published_at": "2021-02-05", "source": "wotc",
                "comment": (
                    "The enchanted land will retain any other supertypes it may have, such as basic or "
                    "legendary. It will also retain any subtypes it may have, such as Forest or Island."
                ),
            },
            {
                "oracle_id": frost, "published_at": "2021-02-05", "source": "wotc",
                "comment": (
                    "The {S} symbol is a generic mana symbol. It represents a cost that can be paid by one mana "
                    "that was produced by a snow source. That mana can be any color or colorless."
                ),
            },
            {
                "oracle_id": owl, "published_at": "2006-07-15", "source": "wotc",
                "comment": (
                    "Rimefeather Owl’s last ability affects all permanents with ice counters on them, whether or "
                    "not it put the ice counters on them."
                ),
            },
        ]
        payload = {
            "schema_version": 1, "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
            "cards": cards, "rulings": rulings,
        }
        path = root / "snow-settings.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        support = [
            write_fixture_card_subset(fixtures, root, filename, names)
            for filename, names in (
                ("fixed-triggered-mana-cards.json", ["Island", "Snow-Covered Forest"]),
                ("activated-self-transform-cards.json", ["Vampire Hexmage"]),
                ("announced-reinforce-cards.json", ["Training Grounds"]),
                ("chosen-type-event-cards.json", ["Confiscate"]),
            )
        ]
        database = root / "snow-settings.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", path, *support], database)
        finish_bound_native_database(cls, database, deck_name="Snow settings")

    def test_snow_has_only_two_live_recipients_and_all_siblings_bind(self):
        from quorune.continuous_effect_model import Layer
        from quorune.object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
        from quorune.semantic_runtime.continuous_components import default_continuous_effect_component_registry
        from quorune.triggered_mana_model import CHOSEN_TRIGGERED_MANA_CAPABILITY

        registry = default_continuous_effect_component_registry()
        capability = "continuous.characteristics.fixed_public_setting"
        for name, line, kind, controller, query in (
            ("Glittering Frost", 2, "attached", None, ObjectQuerySpec(zones=("battlefield",), types_all=("land",))),
            ("Rimefeather Owl", 4, "fixed_query", "any", ObjectQuerySpec(
                zones=("battlefield",), state_predicate=PermanentStatePredicateSpec(counter_name="ice", minimum_counter_count=1),
            )),
        ):
            with self.subTest(name=name):
                record = self.db.lookup(name, fuzzy=False)
                ir = self.assert_shared_capability_required(record.oracle_id, capability)
                self.assertEqual((), ir.material_residuals)
                nodes = ir.faces[0].nodes
                self.assertEqual(record.oracle_text.splitlines(), [record.oracle_text[n.span.start:n.span.end] for n in nodes])
                setting, = (n for n in nodes if capability in n.capability_dependencies)
                self.assertEqual(line, setting.span.line)
                self.assertIn("state_query.permanent.public_state_predicate", setting.capability_closure)
                descriptor, = setting.handlers
                self.assertEqual(Layer.TYPE, registry.source_component_layer(descriptor))
                self.assertEqual({"kind": kind, "predicate": query.to_dict(), "controller": controller,
                                  "exclude_source": False}, descriptor["target"])
                self.assertEqual([{"op": "add_types", "field": "supertypes", "values": ["Snow"]}],
                                 descriptor["modifier"]["type_operations"])
                if kind == "attached":
                    self.assertIn(CHOSEN_TRIGGERED_MANA_CAPABILITY, nodes[-1].capability_dependencies)
                else:
                    self.assertIn("combat.block.flying", nodes[0].capability_dependencies)
                    self.assertIn("continuous.characteristics.query_power_toughness_definition",
                                  nodes[1].capability_dependencies)
                    option, = nodes[2].cost["mana_cost_options"]
                    self.assertEqual((1, 1), (option["requirements"]["GENERIC"], option["snow_payment"]))
                    self.assertEqual("ice", nodes[2].effects[0]["counter"])

    def test_snow_rejects_changed_operation_subject_and_counter_threshold(self):
        for line in ("Enchanted land is snow.", "Permanents with ice counters on them are snow."):
            original = fixed_characteristic_setting_handler(line)[1]
            target = original["target"]
            for wrong in (
                {**target, "controller": "source_controller"},
                {**target, "exclude_source": True},
                {**target, "predicate": {**target["predicate"], "types_all": ["creature"]}},
            ):
                with self.assertRaises(ValueError):
                    FixedCharacteristicSettingsHandler().validate({**original, "target": wrong})
            for mutation in ({"op": "set_types"}, {"field": "card_types"}, {"values": ["Snow", "Legendary"]}):
                changed = deepcopy(original)
                changed["modifier"]["type_operations"][0].update(mutation)
                with self.assertRaises(ValueError):
                    FixedCharacteristicSettingsHandler().validate(changed)
            extra = deepcopy(original)
            extra["modifier"]["power"] = 1
            with self.assertRaises(ValueError):
                FixedCharacteristicSettingsHandler().validate(extra)
        ice = fixed_characteristic_setting_handler("Permanents with ice counters on them are snow.")[1]
        for change in ({"counter_name": "charge"}, {"minimum_counter_count": 2}):
            changed = deepcopy(ice)
            changed["target"]["predicate"]["state_predicate"].update(change)
            with self.assertRaises(ValueError):
                FixedCharacteristicSettingsHandler().validate(changed)
        for text in ("Enchanted creature is snow.", "All permanents are snow.",
                     "Permanents with ice counters on them are snow until end of turn.",
                     "Permanents with charge counters on them are snow."):
            self.assertIsNone(fixed_characteristic_setting_handler(text), text)

    def _tap_enchanted_island(self, game, actor, land):
        from quorune.mana_provenance import mana_provenance_lots
        from quorune.triggered_mana_model import TRIGGERED_MANA_OPTION_FIELD as field
        from test_fixed_mana_abilities import FixedTriggeredManaRuntimeTests

        bonus = FixedTriggeredManaRuntimeTests.bonus_option
        offer = self._activation(game, actor, land)
        self.assertCountEqual([bonus({"U": 1}, {color: 1}) for color in "WUBRG"],
                              offer["choice_schema"][field]["legal_values"])
        principal = "pilot:" + actor
        command = {"action_id": offer["id"], field: bonus({"U": 1}, {"G": 1})}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:D", command)
        assert_rejected_action_preserves_state_hash(
            self, game, principal, {**command, field: bonus({"U": 1}, {"C": 1})})
        scenario.accepted_action(self, game.act, principal, command)
        player = game.state.players[actor]
        self.assertEqual((1, 1), (player.mana_pool["U"], player.mana_pool["G"]))
        self.assertCountEqual([({"U": 1}, True), ({"G": 1}, True)],
                              [(dict(lot.bundle), lot.snow) for lot in mana_provenance_lots(player)])
        self.assertFalse(game.state.stack)

    def _place_ice(self, game, actor, owl, target, *, generic):
        offer = self._activation(game, actor, owl)
        price, = offer["cost_options"]
        self.assertEqual((generic, 1), (price["requirements"]["GENERIC"], price["snow_payment"]))
        command = {"action_id": offer["id"], "cost_option": price["id"], "targets": [target.ref], "pay": "auto"}
        principal = "pilot:" + actor
        assert_rejected_action_preserves_state_hash(self, game, principal, {**command, "targets": ["D"]})
        assert_rejected_action_preserves_state_hash(self, game, "pilot:D", command)
        scenario.accepted_action(self, game.act, principal, command)
        self.assertIsNone(self.resolve(game))

    def test_foreign_land_and_aura_supply_two_snow_units_for_the_land_controller(self):
        from quorune.triggered_mana_model import TRIGGERED_MANA_OPTION_FIELD

        game = self._game(6134801)
        frost = self.add(game.engine, "Glittering Frost", zone="hand")
        land = self.add(game.engine, "Island", seat="B")
        owl = self.add(game.engine, "Rimefeather Owl", seat="B")
        target = self.add(game.engine, "Grizzly Bears")
        remove = self.add(game.engine, "Disenchant", seat="C", zone="hand")
        self._lands(game, "A", "Forest", 3)
        self._lands(game, "C", "Generic Bound Plains", 2)
        scenario.prepare_checkpoint(self, game, frost, owl)
        self.assertEqual((1, 1), self._stats(game, owl))
        offer = self.action(game, "A", frost)
        self.assertIn(land.ref, offer["target_schema"]["legal_refs"])
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:A", {"action_id": offer["id"], "targets": [target.ref], "pay": "auto"})
        self.cast(game, "A", frost, [land.ref])
        self.assertIsNone(self.resolve(game))
        game = self._reload(game)
        self.assertEqual(land.object_id, game.state.cards[frost.object_id].attached_to)
        self.assertEqual(({"land"}, {"island"}, {"basic", "snow"}), self._parts(game, land))
        self.assertEqual((3, 3), self._stats(game, owl))
        self._tap_enchanted_island(game, "B", land)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        game = self._reload(game)
        self._place_ice(game, "B", owl, target, generic=1)
        self.assertFalse(any(game.state.players["B"].mana_pool.values()))
        self.assertEqual(1, game.state.cards[target.object_id].counters["ice"])
        self.assertEqual(({"creature"}, {"bear"}, {"snow"}), self._parts(game, target))
        self.assertEqual((4, 4), self._stats(game, owl))
        self.cast(game, "C", remove, [frost.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(({"land"}, {"island"}, {"basic"}), self._parts(game, land))
        self.assertEqual((2, 2), self._stats(game, owl))
        self.until(game, lambda s: s.state.active_player == "B" and s.state.phase == "precombat_main")
        plain = self._activation(game, "B", land)
        self.assertNotIn(TRIGGERED_MANA_OPTION_FIELD, plain.get("choice_schema", {}))
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": plain["id"]})
        self.assertEqual(1, game.state.players["B"].mana_pool["U"])
        self.assertEqual(0, game.engine._snow_mana_pool("B", None)["U"])
        self._reload(game)

    def test_control_change_keeps_the_attachment_and_moves_both_mana_outputs(self):
        game = self._game(6134802)
        frost = self.add(game.engine, "Glittering Frost", zone="hand")
        land = self.add(game.engine, "Island", seat="B")
        steal = self.add(game.engine, "Confiscate", zone="hand")
        self._lands(game, "A", "Forest", 3)
        self._lands(game, "A", "Island", 6)
        scenario.prepare_checkpoint(self, game, frost, steal)
        for spell in (frost, steal):
            self.cast(game, "A", spell, [land.ref])
            self.assertIsNone(self.resolve(game))
        game = self._reload(game)
        self.assertEqual("A", game.state.cards[land.object_id].controller)
        self.assertEqual(land.object_id, game.state.cards[frost.object_id].attached_to)
        self.assertEqual(({"land"}, {"island"}, {"basic", "snow"}), self._parts(game, land))
        self._tap_enchanted_island(game, "A", land)
        self.assertFalse(any(game.state.players["B"].mana_pool.values()))
        self._reload(game)

    def test_existing_ice_counts_once_across_controllers_until_counter_or_source_leaves(self):
        game = self._game(6134803)
        owl = self.add(game.engine, "Rimefeather Owl", zone="hand")
        body = self.add(game.engine, "Grizzly Bears", seat="B")
        body.counters["ice"] = 2
        land = self.add(game.engine, "Forest", seat="C")
        land.counters["ice"] = 1
        ordinary = self.add(game.engine, "Generic Bound Body")
        ordinary.counters["charge"] = 1
        native = self.add(game.engine, "Snow-Covered Forest", seat="D")
        hexmage = self.add(game.engine, "Vampire Hexmage", seat="B")
        bounce = self.add(game.engine, "Unsummon", seat="C", zone="hand")
        self._lands(game, "A", "Island", 7)
        self._lands(game, "C", "Island", 1)
        scenario.prepare_checkpoint(self, game, owl, hexmage)
        self.assertNotIn("snow", self._parts(game, body)[2])
        self.cast(game, "A", owl)
        self.assertIsNone(self.resolve(game))
        self.assertIn("flying", game.engine._combat_keywords(game.state.cards[owl.object_id]))
        self.assertEqual((4, 4), self._stats(game, owl))
        self.assertIn("snow", self._parts(game, body)[2])
        self.assertNotIn("snow", self._parts(game, ordinary)[2])
        self.assertEqual(({"land"}, {"forest"}, {"basic", "snow"}), self._parts(game, land))
        action = self._activation(game, "B", hexmage)
        scenario.accepted_action(self, game.act, "pilot:B",
                                 {"action_id": action["id"], "targets": [body.ref], "pay": "auto"})
        self.assertIsNone(self.resolve(game))
        game = self._reload(game)
        self.assertNotIn("ice", game.state.cards[body.object_id].counters)
        self.assertNotIn("snow", self._parts(game, body)[2])
        self.assertEqual((3, 3), self._stats(game, owl))
        self.cast(game, "C", bounce, [owl.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[owl.object_id].zone)
        self.assertEqual(1, game.state.cards[land.object_id].counters["ice"])
        self.assertNotIn("snow", self._parts(game, land)[2])
        self.assertIn("snow", self._parts(game, native)[2])
        self._reload(game)

    def test_reduction_preserves_the_snow_requirement_and_another_ice_counter_adds_no_permanent(self):
        for snow in (False, True):
            with self.subTest(snow=snow):
                game = self._game(6134804 + snow)
                owl = self.add(game.engine, "Rimefeather Owl")
                grounds = self.add(game.engine, "Training Grounds")
                marked = self.add(game.engine, "Generic Bound Mentor", seat="C")
                marked.counters["ice"] = 1
                land = self.add(game.engine, "Snow-Covered Forest" if snow else "Forest")
                scenario.prepare_checkpoint(self, game, owl, grounds)
                if not snow:
                    action = "activate:" + owl.ref + ":ab3"
                    actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    self.assertNotIn(action, {row["id"] for row in actions})
                    assert_rejected_action_preserves_state_hash(
                        self, game, "pilot:A", {"action_id": action, "targets": [marked.ref], "pay": "auto"})
                    self.assertFalse(game.state.cards[land.object_id].tapped)
                else:
                    self.assertEqual((3, 3), self._stats(game, owl))
                    self._place_ice(game, "A", owl, marked, generic=0)
                    self.assertTrue(game.state.cards[land.object_id].tapped)
                    self.assertEqual(2, game.state.cards[marked.object_id].counters["ice"])
                    self.assertEqual((3, 3), self._stats(game, owl))
                self._reload(game)


if __name__=='__main__':unittest.main()
