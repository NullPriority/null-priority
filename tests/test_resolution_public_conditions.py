from __future__ import annotations
import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

import copy
import json
import unittest
from pathlib import Path
import tempfile
from dataclasses import replace
from unittest.mock import patch

from quorune.compiler.resolution_condition_templates import resolution_condition_template
from quorune.oracle_ir import _reviewed_effect_template
from quorune.resolution_conditions import RESOLUTION_CONDITION_CAPABILITY
from quorune.rules.capabilities import capability_dependencies_for_node
from quorune.rules.capabilities import load_default_capability_registry
from quorune.record import authoritative_state_hash
from scripts.compact_ci_dependencies import read_card_fixture
from scripts.build_test_database import build_fixture_database
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup, native_database_teardown
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


class ResolutionPublicConditionCompilerTests(unittest.TestCase):
    def test_empty_observer_scan_checks_independent_self_subscriptions(self):
        from types import SimpleNamespace
        from quorune.characteristic_read_frames import pinned_oracle_program_reads
        from quorune.rules.event_subscriptions import FixedEventSubscription, FixedEventSubscriptionSet
        from quorune.trigger_discovery import _no_registered_observers

        program = SimpleNamespace(event="spell.cast", event_condition=None)
        host = SimpleNamespace(semantics=SimpleNamespace(
            runtime_handler_compatibility_enabled=False, programs=lambda: [program],
            _oracle_lookup_identity=object(),
        ))
        self.assertFalse(_no_registered_observers(host, "creature.enter", ()))
        with pinned_oracle_program_reads(host.semantics):
            self.assertTrue(_no_registered_observers(host, "creature.enter", ()))
            program.event_condition = FixedEventSubscriptionSet((
                FixedEventSubscription("spell.cast"),
                FixedEventSubscription("creature.enter.self"),
            )).to_condition()
            host.semantics._oracle_lookup_identity = object()
            self.assertFalse(_no_registered_observers(host, "creature.enter", ()))

    def test_artifact_threshold_tap_then_exile_closes_one_original_target(self):
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.resolution_condition_shapes import resolution_condition_node_capabilities
        from test_bound_effect_programs import record

        registry = load_default_capability_registry()
        template = "Tap target creature.\nIf you control {count} or more artifacts, exile that creature."
        for count in ("two", "three"):
            material = template.format(count=count)
            compiled = compile_oracle_card(record(material), capability_registry=registry)
            self.assertEqual("exact", compiled.status, compiled.material_residuals)
            node, = compiled.faces[0].nodes
            self.assertEqual(material, node.text)
            prefix, condition = node.effects
            self.assertEqual({"op": "tap", "card": "$target.0"}, prefix)
            self.assertEqual([{"op": "exile_permanent", "card": "$target.0"}], condition["effects"])
            self.assertEqual(1, node.target_schema["count"])
            forged = copy.deepcopy(condition)
            forged["effects"][0]["card"] = "$target.1"
            self.assertEqual((), resolution_condition_node_capabilities(
                effects=(prefix, forged), target_schema=node.target_schema, mechanic_ids=node.mechanics,
            ))
            self.assertEqual((), resolution_condition_node_capabilities(
                effects=(condition,), target_schema=node.target_schema, mechanic_ids=node.mechanics,
            ))

        for body in (
            "Tap target creature. If you control three or more lands, exile that creature.",
            "Tap target creature. If you control three or more artifacts, exile another target creature.",
            "Tap target creature. If you control three or more artifacts, exile that creature. Rewrite history.",
        ):
            compiled = compile_oracle_card(record(body), capability_registry=registry)
            self.assertNotEqual("exact", compiled.status)

    def test_controlled_land_threshold_repeats_only_the_draw_and_tapped_entry(self):
        from test_bound_effect_programs import record
        from quorune.oracle_ir import compile_oracle_card

        registry = load_default_capability_registry()
        text = (
            "{T}, Sacrifice another creature: Draw a card. "
            "You may put a land card from your hand onto the battlefield tapped. "
            "If you control six or more lands, repeat this process once."
        )
        ir = compile_oracle_card(
            record(text, "Creature — Human"),
            capability_registry=registry,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.to_dict())
        node, = ir.faces[0].nodes
        draw, entry, repeat = node.effects
        self.assertEqual(("draw", "put_card_from_hand"), (draw["op"], entry["op"]))
        self.assertEqual(1, draw["count"])
        self.assertIs(entry["tapped"], True)
        self.assertEqual("apply_if_public_condition", repeat["op"])
        self.assertEqual(6, repeat["condition"]["amount"])
        self.assertEqual([draw, entry], repeat["effects"])
        self.assertTrue(node.cost["tap_source"])
        self.assertEqual("sacrifice_one", node.cost["choices"][0]["k"])
        for invalid in (
            text.replace("repeat this process once", "repeat this process twice"),
            text.replace("draw a card", "draw two cards").replace("Draw a card", "Draw two cards"),
            text.replace("a land card", "a basic land card"),
            text.replace("more lands", "more creatures"),
        ):
            with self.subTest(invalid=invalid):
                unsupported = compile_oracle_card(
                    record(invalid, "Creature — Human"),
                    capability_registry=registry,
                    capability_profile="commander_review",
                )
                self.assertTrue(unsupported.material_residuals)

    def test_public_alternative_preserves_prefix_and_validates_both_result_shapes(self):
        from quorune.resolution_conditions import RESOLUTION_ALTERNATIVE_SCHEMA_VERSION
        from quorune.rules.resolution_condition_shapes import resolution_condition_node_capabilities

        text = ("Target player mills three cards. Then if a graveyard has twenty or more cards in it, "
                "you draw three cards. Otherwise, you draw a card.")
        template, effects, target, mechanics = _reviewed_effect_template(text, card_name="Condition Witness")
        self.assertEqual("fixed-resolution-public-alternative-v1", template)
        mill, condition = effects
        self.assertEqual("mill", mill["op"])
        self.assertEqual(RESOLUTION_ALTERNATIVE_SCHEMA_VERSION, condition["schema_version"])
        self.assertEqual((3, 1), (condition["effects"][0]["count"], condition["otherwise_effects"][0]["count"]))
        self.assertEqual("any_graveyard_count_at_least", condition["condition"]["fact"])
        dependencies = resolution_condition_node_capabilities(
            effects=effects, target_schema=target, mechanic_ids=mechanics,
        )
        self.assertIn("state_query.public_zone.condition", dependencies)
        self.assertNotIn("resolution.effect.fixed_public_self_replacement", dependencies)
        for bad_branch in (
            {**condition, "schema_version": 13.0},
            {**condition, "otherwise_effects": [{"op": "unknown_operation"}]},
            {**condition, "otherwise_effects": [condition["otherwise_effects"][0]] * 2},
            {**condition, "otherwise_effects": [{**condition["otherwise_effects"][0], "player": "$target.0"}]},
        ):
            self.assertEqual((), resolution_condition_node_capabilities(
                effects=(mill, bad_branch), target_schema=target, mechanic_ids=mechanics,
            ))
        for invalid in (
            text.replace("you draw a card.", "target player draws a card."),
            text.replace("you draw a card.", "you draw a card if it died this way."),
            text + " Revise the result.",
        ):
            self.assertIsNone(_reviewed_effect_template(invalid, card_name="Condition Witness")[0])

    def test_dual_departure_usage_limit_remains_outside_supported_nondeparture_contract(self):
        from test_bound_effect_programs import record
        from quorune.oracle_ir import compile_oracle_card
        registry=load_default_capability_registry()
        for text in (
            'When this creature enters and when this creature dies, draw a card. This ability triggers only once each turn.',
            'When this artifact enters and when you sacrifice it, draw a card. This ability triggers only once each turn.',
        ):
            ir=compile_oracle_card(record(text,'Creature — Human'),capability_registry=registry,capability_profile='commander_review')
            self.assertNotEqual('exact',ir.status,text)
        from quorune.rules.trigger_limits import validate_program_trigger_limit,TRIGGER_ONCE_PER_TURN_CAPABILITY
        from types import SimpleNamespace
        for event in ('creature.dies','creature.dies.self','permanent.sacrificed','permanent.sacrificed.self'):
            program=SimpleNamespace(event='permanent.enter',active_zone='battlefield',trigger_limit={'schema_version':1,'kind':'once_per_turn'},
                capability_dependencies=(TRIGGER_ONCE_PER_TURN_CAPABILITY,),event_condition={'event_subscriptions':[
                    {'event':'permanent.enter','condition':None},{'event':event,'condition':None}]})
            with self.assertRaisesRegex(ValueError,'nondeparture'):validate_program_trigger_limit(program)

    def test_independent_children_preserve_standalone_source_global_and_departure_meaning(self):
        from test_bound_effect_programs import record
        from quorune.oracle_ir import compile_oracle_card
        from quorune.compiler.fixed_counter_trigger_nodes import fixed_counter_trigger_binding,_public_state_source_self_trigger_binding
        from quorune.trigger_discovery import semantic_event_matches
        from quorune.model import CardInstance
        from types import SimpleNamespace
        source=CardInstance(object_id='observer',ref='observer',oracle_id='fixture:source',printed_name='Fixture',
            owner='A',controller='A',zone='battlefield')
        host=SimpleNamespace(active_seats=tuple('ABCD'),state=SimpleNamespace(cards={},active_player='C'))
        registry=load_default_capability_registry()
        profiles=(
            ('Whenever this creature deals combat damage to a player','damage.dealt',{'target_kind':'player','combat':True}),
            ('Whenever this creature deals damage to an opponent','damage.dealt',{'target_kind':'player','target':'B','player':'B','combat':False}),
            ('Whenever this creature attacks','creature.attacks',{}),
            ('Whenever this creature blocks','creature.blocks',{}),
            ('Whenever this creature becomes blocked','creature.becomes_blocked',{}),
            ('When this creature dies','creature.dies',{'previous_controller':'A','types':['creature']}),
            ('When you sacrifice this creature','permanent.sacrificed',{'previous_controller':'A','types':['creature']}),
            ('When this creature is turned face up','permanent.turned_face_up',{}),
        )
        for prefix,event,facts in profiles:
            with self.subTest(prefix=prefix):
                child=fixed_counter_trigger_binding(prefix+', draw a card.',card_name='Fixture') or _public_state_source_self_trigger_binding(prefix+', draw a card.',card_name='Fixture')
                ir=compile_oracle_card(record('When this creature enters and '+prefix.casefold()+', draw a card.','Creature — Human'),
                    capability_registry=registry,capability_profile='commander_review')
                self.assertEqual('exact',ir.status,ir.to_dict())
                node=next(n for n in ir.faces[0].nodes if n.kind=='triggered_ability')
                child_program=SimpleNamespace(event=child.event.value,event_condition=child.event_condition,
                    active_zone=child.active_zone,capability_dependencies=child.public_capabilities)
                composed=SimpleNamespace(event=node.event,event_condition=node.event_condition,
                    active_zone=node.active_zone,capability_dependencies=node.capability_dependencies)
                for ref,expected in (('observer',True),('friendly',False),('opponent',False),('same-name',False)):
                    context={**facts,'card':ref,'controller':'B' if ref=='opponent' else 'A'}
                    if event=='damage.dealt':
                        context['source_logical_object_id']=source.logical_object_id if ref==source.ref else ref+'@0'
                    standalone=semantic_event_matches(host,child_program,source,event,context)
                    combined=semantic_event_matches(host,composed,source,event,context)
                    self.assertEqual(expected,standalone,context)
                    self.assertEqual(standalone,combined,context)
                if event=='damage.dealt':
                    for identity in (None,source.logical_object_id+'-old'):
                        context={**facts,'card':source.ref,'controller':'A'}
                        if identity is not None:context['source_logical_object_id']=identity
                        self.assertFalse(semantic_event_matches(host,child_program,source,event,context),context)
                        self.assertFalse(semantic_event_matches(host,composed,source,event,context),context)
        for prefix in ('Whenever a player casts a spell','Whenever you cast a Spirit spell'):
            child=fixed_counter_trigger_binding(prefix+', draw a card.',card_name='Fixture')
            ir=compile_oracle_card(record('When this creature enters and '+prefix.casefold()+', draw a card.','Creature — Human'),capability_registry=registry)
            self.assertEqual('exact',ir.status)
            node=next(n for n in ir.faces[0].nodes if n.kind=='triggered_ability')
            for controller in 'AB':
                context={'card':'unrelated-spell','controller':controller,'subtypes':['spirit'],'types':['creature'],'mana_value':2}
                expected=prefix.startswith('Whenever a player') or controller=='A'
                self.assertEqual(expected,semantic_event_matches(host,SimpleNamespace(event=child.event.value,
                    event_condition=child.event_condition,active_zone=child.active_zone),source,'spell.cast',context))
                self.assertEqual(expected,semantic_event_matches(host,SimpleNamespace(event=node.event,
                    event_condition=node.event_condition,active_zone=node.active_zone),source,'spell.cast',context))
        prefix='Whenever this creature is dealt damage'
        child=fixed_counter_trigger_binding(prefix+', draw a card.',card_name='Fixture')
        ir=compile_oracle_card(record('When this creature enters and '+prefix.casefold()+', draw a card.','Creature — Human'),capability_registry=registry)
        self.assertEqual('exact',ir.status)
        node=next(n for n in ir.faces[0].nodes if n.kind=='triggered_ability')
        for target in ('observer','friendly','opponent'):
            context={'card':target,'target':target,'combat':False,'target_kind':'permanent'}
            expected=target=='observer'
            for event,condition,zone in ((child.event.value,child.event_condition,child.active_zone),(node.event,node.event_condition,node.active_zone)):
                self.assertEqual(expected,semantic_event_matches(host,SimpleNamespace(event=event,event_condition=condition,active_zone=zone),
                    source,'damage.received',context))

    def test_independent_damage_child_keeps_source_identity_in_event_and_predicate(self):
        from test_bound_effect_programs import record
        from quorune.oracle_ir import compile_oracle_card
        from quorune.compiler.fixed_counter_trigger_nodes import fixed_counter_trigger_binding
        from quorune.rules.event_subscriptions import FixedEventSubscriptionSet
        from quorune.trigger_discovery import semantic_event_matches
        from types import SimpleNamespace
        registry=load_default_capability_registry()
        body='draw a card.'
        child=fixed_counter_trigger_binding('Whenever this creature deals combat damage to a player, '+body,card_name='Fixture')
        self.assertEqual('damage.dealt.self',child.event.value)
        combined=compile_oracle_card(record('When this creature enters and whenever this creature deals combat damage to a player, '+body,
            'Creature — Human'),capability_registry=registry,capability_profile='commander_review')
        self.assertEqual('exact',combined.status,combined.to_dict())
        node=next(n for n in combined.faces[0].nodes if n.kind=='triggered_ability')
        subscriptions=FixedEventSubscriptionSet.from_condition(node.event_condition)
        self.assertEqual(2,len(subscriptions.subscriptions))
        host=SimpleNamespace(active_seats=tuple('ABCD'),state=SimpleNamespace(cards={},active_player='A'))
        from quorune.model import CardInstance
        source=CardInstance(object_id='source',ref='actual-source',oracle_id='fixture:dual-source',
            printed_name='Fixture',owner='A',controller='A',zone='battlefield')
        standalone=SimpleNamespace(event=child.event.value,event_condition=child.event_condition,
            active_zone=child.active_zone,capability_dependencies=child.public_capabilities)
        program=SimpleNamespace(event=node.event,event_condition=node.event_condition,
            active_zone=node.active_zone,capability_dependencies=node.capability_dependencies)
        cases=(('actual-source',True,'player',True),('friendly-other',True,'player',False),
               ('opponent-other',True,'player',False),('same-name-other',True,'player',False),
               ('actual-source',False,'player',False),('actual-source',True,'permanent',False))
        for card,combat,target_kind,expected in cases:
            context={'card':card,'combat':combat,'target_kind':target_kind,'source_controller':'A' if card!='opponent-other' else 'B',
                'source_logical_object_id':source.logical_object_id if card==source.ref else card+'@0'}
            self.assertEqual(expected,semantic_event_matches(host,standalone,source,'damage.dealt',context),context)
            self.assertEqual(expected,semantic_event_matches(host,program,source,'damage.dealt',context),context)
        for identity in (None,source.logical_object_id+'-old'):
            context={'card':source.ref,'combat':True,'target_kind':'player','source_controller':'A'}
            if identity is not None:context['source_logical_object_id']=identity
            self.assertFalse(semantic_event_matches(host,standalone,source,'damage.dealt',context),context)
            self.assertFalse(semantic_event_matches(host,program,source,'damage.dealt',context),context)

    def test_fixed_numeric_existence_condition_has_explicit_timing_and_closed_value(self):
        from test_bound_effect_programs import record
        from quorune.oracle_ir import compile_oracle_card
        from quorune.compiler.public_state_queries import fixed_public_state_condition
        from quorune.continuous_conditions import FixedPublicStateConditionSpec
        registry = load_default_capability_registry()
        text = 'When this creature enters, if you control a creature with power 4 or greater, draw a card.'
        ir = compile_oracle_card(record(text, 'Creature — Human'), capability_registry=registry, capability_profile='commander_review')
        self.assertEqual('exact', ir.status, ir.material_residuals)
        condition = fixed_public_state_condition('you control a creature with power 4 or greater', source_name='Fixture')
        self.assertEqual(5, condition.schema_version)
        self.assertEqual(condition, FixedPublicStateConditionSpec.from_dict(condition.to_dict()))
        raw = read_capability_registry_document(ROOT / 'quorune/rules/capability-registry.json')
        row = next(c for c in raw['capabilities'] if c['id'] == 'condition.creature.fixed_numeric_exists')
        row.update(status='blocked', blockers=['Independent numeric-condition dependency mutation'])
        from quorune.rules.capabilities import CapabilityRegistry
        altered = CapabilityRegistry(raw)
        altered.mark_evidence_verified(registry.evidence_fingerprint)
        self.assertNotEqual('exact', compile_oracle_card(record(text, 'Creature — Human'), capability_registry=altered).status)
        for value in ('X', '-1', 'four and this creature gets +1/+1'):
            self.assertIsNone(fixed_public_state_condition('you control a creature with power ' + value + ' or greater', source_name='Fixture'))
        # No static characteristic condition may read itself through final P/T.
        static = 'As long as you control a creature with power 4 or greater, this creature gets +1/+1.'
        self.assertNotEqual('exact', compile_oracle_card(record(static, 'Creature — Human'), capability_registry=registry).status)

    def test_numeric_existence_schema_rejects_malformed_values_and_kills_comparison_mutant(self):
        from quorune.compiler.public_state_queries import fixed_public_state_condition
        from quorune.continuous_conditions import FixedPublicStateConditionSpec, FixedPublicStateConditionError
        condition = fixed_public_state_condition('you control a creature with power 4 or greater', source_name='Fixture')
        for change in ({'schema_version': 2}, {'amount': True}, {'quantity': {}}, {'predicate': {**condition.predicate.to_dict(), 'controller': '$controller'}}):
            with self.assertRaises(FixedPublicStateConditionError):
                FixedPublicStateConditionSpec.from_dict({**condition.to_dict(), **change})
        from quorune.target_numeric import TargetNumericCharacteristicSpec
        with patch.object(TargetNumericCharacteristicSpec, 'permits', return_value=True):
            with self.assertRaises(AssertionError):
                self.assertFalse(condition.predicate.numeric_characteristic.permits(power=3, toughness=3))

    def test_numeric_existence_unavailable_stats_fail_closed_and_phased_objects_do_not_count(self):
        from types import SimpleNamespace
        from quorune.compiler.public_state_queries import fixed_public_state_condition
        from quorune.continuous_conditions import FixedPublicStateConditionError
        from quorune.card_programs.runtime import fixed_public_state_condition_matches
        from quorune.resolution_conditions import ResolutionConditionBinding
        from quorune.object_query import ObjectQueryResult
        condition = fixed_public_state_condition('you control a creature with power 4 or greater', source_name='Fixture')
        candidate = SimpleNamespace(object_id='one')
        state = SimpleNamespace(players={'A': SimpleNamespace(zones={'battlefield':['one'],'hand':[],'graveyard':[]},life=40,in_game=True)}, cards={'one':candidate},turn_order=['A'],turn_sequence=1,active_player='A')
        row = ObjectQueryResult(object_id='one',ref='one',printed_name='Fixture',owner='A',controller='A',zone='battlefield',types=('creature',),effective_power=None,effective_toughness=2)
        with self.assertRaises(FixedPublicStateConditionError):
            fixed_public_state_condition_matches(state, ResolutionConditionBinding(controller='A'), condition, public_object_resolver=lambda _: row, quantity_resolver=None, require_available=True)
        self.assertFalse(fixed_public_state_condition_matches(state, ResolutionConditionBinding(controller='A'), condition, public_object_resolver=lambda _: replace(row,effective_power=8,phased_out=True), quantity_resolver=None, require_available=True))

    def test_independent_dual_event_subscription_keeps_each_condition(self):
        from test_bound_effect_programs import record
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.event_subscriptions import FixedEventSubscriptionSet
        text = 'When this enchantment enters and whenever you cast a spell with mana value 5 or greater, draw a card.'
        ir = compile_oracle_card(record(text, 'Enchantment'), capability_registry=load_default_capability_registry())
        self.assertEqual('exact', ir.status, ir.material_residuals)
        node = next(n for n in ir.faces[0].nodes if n.kind == 'triggered_ability')
        subscriptions = FixedEventSubscriptionSet.from_condition(node.event_condition)
        self.assertEqual({'permanent.enter','spell.cast'}, {r.event.removesuffix('.self') for r in subscriptions.subscriptions})
        self.assertEqual(2, len(subscriptions.subscriptions))
        self.assertIn('fixed_multi_event_subscription', node.runtime_coverage)
        self.assertIn('trigger.subscription.fixed_multi_event', node.capability_dependencies)

    def test_independent_dual_event_rejects_nested_or_unrepresented_prefixes_and_mutant(self):
        from test_bound_effect_programs import record
        from quorune.oracle_ir import compile_oracle_card
        from quorune.compiler import fixed_public_multi_event_bindings as owner
        registry = load_default_capability_registry()
        for text in (
            'When this enchantment enters and whenever a player rewrites history, draw a card.',
            'When this enchantment enters and whenever you cast a spell and whenever you gain life, draw a card.',
            'When this creature enters and whenever another creature enters, draw a card.',
            'When you cycle this card and when this creature dies, draw a card.',
        ):
            self.assertNotEqual('exact', compile_oracle_card(record(text, 'Creature — Human'), capability_registry=registry).status)
        with patch.object(owner, 'fixed_public_multi_event_binding_spec', return_value=None):
            with self.assertRaises(AssertionError):
                self.test_independent_dual_event_subscription_keeps_each_condition()

    def test_qualified_zone_event_pair_preserves_each_occurrence_predicate(self):
        from test_bound_effect_programs import record
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.event_subscriptions import FixedEventSubscriptionSet
        text = 'Whenever another creature you control enters or dies, draw a card.'
        ir = compile_oracle_card(record(text, 'Enchantment'), capability_registry=load_default_capability_registry())
        self.assertEqual('exact', ir.status, ir.material_residuals)
        node = next(n for n in ir.faces[0].nodes if n.kind == 'triggered_ability')
        subscriptions = FixedEventSubscriptionSet.from_condition(node.event_condition)
        self.assertEqual({'permanent.enter','creature.dies'}, {r.event for r in subscriptions.subscriptions})
        for row in subscriptions.subscriptions:
            condition = str(row.condition)
            self.assertIn('$source.controller', condition)
            self.assertIn('$source.ref', condition)
            self.assertIn('creature', condition)

    def test_qualified_event_pair_unknown_predicate_and_parser_omission_fail_closed(self):
        from test_bound_effect_programs import record
        from quorune.oracle_ir import compile_oracle_card
        from quorune.compiler import fixed_public_multi_event_bindings as owner
        registry = load_default_capability_registry()
        for text in (
            'Whenever another creature you control with an unknown quality enters or dies, draw a card.',
            'Whenever one or more creatures you control enter or die, draw a card.',
            'Whenever another creature you control enters, dies, or attacks, draw a card.',
        ):
            self.assertNotEqual('exact', compile_oracle_card(record(text, 'Enchantment'), capability_registry=registry).status)
        with patch.object(owner, 'fixed_public_multi_event_binding_spec', return_value=None):
            with self.assertRaises(AssertionError):
                self.test_qualified_zone_event_pair_preserves_each_occurrence_predicate()

    def test_bare_subtype_condition_retains_permanent_not_creature_domain(self):
        # CR 109.2: a bare subtype denotes battlefield permanents, including Kindred.
        from quorune.compiler.public_state_queries import fixed_public_state_condition
        bare = fixed_public_state_condition("you control a Faerie", source_name="Generic Condition")
        creature = fixed_public_state_condition("you control a Faerie creature", source_name="Generic Condition")
        self.assertEqual(("faerie",), bare.quantity.query.subtypes_all)
        self.assertEqual((), bare.quantity.query.types_all)
        self.assertEqual(("creature",), creature.quantity.query.types_all)

    def test_derived_conditional_results_remain_residual_without_timing_proof(self):
        examples = (
            "If you control an artifact, you gain life equal to this creature's power.",
            "If you control an artifact, draw a card for each creature you control.",
            "If you control an artifact, this creature gets +1/+1 until end of turn.",
            "If you control an artifact, draw a card at the beginning of the next turn's upkeep.",
            "Draw a card at the beginning of the next turn's upkeep. If you control an artifact, draw a card.",
        )
        for text in examples:
            with self.subTest(text=text):
                compiled = _reviewed_effect_template(text, card_name="Generic Condition", source_is_permanent=True)
                self.assertIsNone(compiled[0], "Derived conditional results are outside the fixed-result boundary")
        # The existing unconditional quantity owners remain available.
        for body in ("You gain life equal to this creature's power.", "Draw a card for each creature you control."):
            self.assertIsNotNone(_reviewed_effect_template(body, card_name="Generic Condition", source_is_permanent=True)[0])

    def test_condition_uses_real_spell_trigger_and_activation_shells(self):
        from test_bound_effect_programs import record
        from quorune.oracle_ir import compile_oracle_card

        registry = load_default_capability_registry()
        for text, type_line, expected_kind in (
            ("Draw a card. If you control an artifact, you gain 3 life.", "Instant", "spell_ability"),
            ("When this creature enters, draw a card. If you control an artifact, you gain 3 life.", "Creature — Wizard", "triggered_ability"),
            ("{T}: Draw a card. If you control an artifact, you gain 3 life.", "Creature — Wizard", "activated_ability"),
            ("{1}, Sacrifice this artifact: Draw a card. If you control an artifact, you gain 3 life.", "Artifact", "activated_ability"),
        ):
            with self.subTest(text=text):
                compiled = compile_oracle_card(record(text, type_line), capability_registry=registry, capability_profile="commander_review")
                self.assertEqual("exact", compiled.status, compiled.material_residuals)
                node = next(node for face in compiled.faces for node in face.nodes if node.kind == expected_kind)
                self.assertIn(RESOLUTION_CONDITION_CAPABILITY, node.capability_dependencies)

    def test_condition_keeps_printed_order_and_child_capability_shapes(self):
        examples = (
            ("Destroy target creature. If a creature died this turn, draw a card.", "destroy", "draw"),
            ("Draw a card. If you have 5 or less life, you gain 3 life.", "draw", "life"),
            ("Create a Treasure token. If you control an artifact, draw a card.", "create_token", "draw"),
            ("Draw a card. If you control a blue creature, draw a card, then discard a card.", "draw", "draw"),
        )
        for text, prefix_op, child_op in examples:
            with self.subTest(text=text):
                template, effects, schema, mechanics = _reviewed_effect_template(text, card_name="Generic Condition")
                self.assertEqual(template, "fixed-resolution-public-condition-v1")
                self.assertEqual(effects[0]["op"], prefix_op)
                self.assertEqual(effects[-1]["op"], "apply_if_public_condition")
                self.assertEqual(effects[-1]["effects"][0]["op"], child_op)
                dependencies = capability_dependencies_for_node(effects=effects, target_schema=schema, mechanic_ids=mechanics)
                self.assertIn(RESOLUTION_CONDITION_CAPABILITY, dependencies)
                malformed = copy.deepcopy(effects)
                malformed[-1]["condition"]["amount"] = True
                self.assertEqual(capability_dependencies_for_node(effects=malformed, target_schema=schema, mechanic_ids=mechanics), ())
                wrong = copy.deepcopy(effects)
                wrong[-1]["effects"][0]["op"] = "unrepresented_operation"
                self.assertEqual(capability_dependencies_for_node(effects=wrong, target_schema=schema, mechanic_ids=mechanics), ())

    def test_suffix_guards_one_result_and_preserves_the_complete_prefix(self):
        leading = "Draw a card. If you have no cards in hand, you gain 3 life."
        trailing = "Draw a card. You gain 3 life if you have no cards in hand."
        compile_effect = lambda text: _reviewed_effect_template(text, card_name="Condition Witness")
        expected = compile_effect(leading)
        self.assertEqual("fixed-resolution-public-condition-v1", expected[0])
        self.assertEqual(expected, compile_effect(trailing))
        for text in (
            "Draw a card, then discard a card if you control an artifact.",
            "Destroy target creature if you control an artifact.",
            "Draw a card if that creature died this way.",
        ):
            with self.subTest(text=text):
                self.assertIsNone(resolution_condition_template(text, source_name="Condition Witness",
                    compile_component=compile_effect))

    def test_graveyard_count_spellings_share_the_typed_creature_card_query(self):
        from quorune.compiler.public_state_queries import fixed_public_state_condition

        first = fixed_public_state_condition("there are four or more creature cards in your graveyard", source_name="Witness")
        second = fixed_public_state_condition("you have four or more creature cards in your graveyard", source_name="Witness")
        self.assertIsNotNone(first)
        self.assertEqual(first, second)
        self.assertEqual(4, second.amount)
        self.assertEqual(("graveyard",), second.quantity.query.zones)
        self.assertEqual(("creature",), second.quantity.query.types_all)
        self.assertIs(second.quantity.query.token, False)
        self.assertIsNone(fixed_public_state_condition("you have 0 or more creature cards in your graveyard", source_name="Witness"))

    def test_conditional_exclusions_are_fully_consumed(self):
        for text in (
            "Draw a card. If you control an artifact, draw X cards instead.",
            "Draw a card. If you control an artifact, destroy target creature.",
            "Draw a card. If this creature has flying, draw a card.",
            "Draw a card. If you control another creature, draw a card.",
            "Draw a card. If you control an artifact, draw a card. Otherwise, target player gains 3 life.",
            "Draw a card. If you control an artifact, if you control a creature, draw a card.",
        ):
            with self.subTest(text=text):
                self.assertIsNone(resolution_condition_template(
                    text, source_name="Generic Condition",
                    compile_component=lambda body: _reviewed_effect_template(body, card_name="Generic Condition"),
                ))

    def test_handler_binds_controller_and_rejects_unavailable_facts(self):
        from quorune.semantic_choices.resolution_condition import PublicResolutionConditionHandler
        from quorune.semantic_choices.context import SemanticChoiceContext, SnapshotSemanticChoiceQuery
        from quorune.util import stable_json
        from quorune.semantic_choices.model import SemanticChoiceError

        effect = _reviewed_effect_template("If you have 5 or less life, draw a card.", card_name="Generic Condition")[1][0]
        effect = {**effect, "player": "A"}
        effect["effects"][0]["player"] = "A"
        context = SemanticChoiceContext(
            actor="A", stack_ref="stack:condition", stack_controller="A", stack_label="Condition",
            source_ref="old-source", card_ref=None, semantic_program_id="generic-condition", semantic_program_version=1,
            query=SnapshotSemanticChoiceQuery(seat_order=("A", "B", "C", "D"), active_order=("A", "B", "C", "D")),
        )
        handler = PublicResolutionConditionHandler()
        with self.assertRaisesRegex(ValueError, "not materialized"):
            handler.prepare(effect, context)
        for matches in (False, True):
            query = replace(context.query, resolution_condition_facts={stable_json(effect["condition"]): matches})
            preparation = handler.prepare(effect, replace(context, query=query))
            self.assertIsNone(preparation.request)
            self.assertEqual(int(matches), len(preparation.auto_continue.prepend_effects))
        with self.assertRaisesRegex(SemanticChoiceError, "resolving controller"):
            handler.prepare({**effect, "player": "B"}, context)

    def test_canonical_query_distinguishes_unavailable_history_from_false(self):
        from types import SimpleNamespace
        from quorune.card_programs.runtime import fixed_public_state_condition_matches
        from quorune.compiler.public_state_queries import fixed_public_state_condition
        from quorune.resolution_conditions import ResolutionConditionBinding
        from quorune.continuous_conditions import FixedPublicStateConditionError

        state = SimpleNamespace(players={"A": SimpleNamespace(life=40, in_game=True, zones={"hand": [], "graveyard": []})},
            cards={}, active_player="A", turn_sequence=1, turn_order=("A",), turn_history=None)
        condition = fixed_public_state_condition("a creature died this turn", source_name="Generic Condition")
        binding = ResolutionConditionBinding(controller="A")
        self.assertFalse(fixed_public_state_condition_matches(state, binding, condition,
            public_object_resolver=None, quantity_resolver=None))
        with self.assertRaisesRegex(FixedPublicStateConditionError, "unavailable"):
            fixed_public_state_condition_matches(state, binding, condition,
                public_object_resolver=None, quantity_resolver=None, require_available=True)


class IndependentDualSourceEventRuntimeTests(unittest.TestCase):
    from test_bound_effect_programs import BoundEffectProgramRuntimeTests as _Actions
    add=_Actions.add
    ready=_Actions.ready
    checkpoint=_Actions.checkpoint
    resolve=_Actions.resolve
    replay=_Actions.replay

    setUpClass = native_fixture.bound_native_database_setup(
        filename='dual-source.sqlite3',
        sources=('bound-effect-program-cards.json', 'independent-dual-source-events.json'),
        deck_name='Generic Dual Source Deck',
    )

    tearDownClass = native_database_teardown()

    def session(self,seed):
        from quorune.semantics import SemanticRegistry
        session=self._Actions.session(self,seed);engine=session.engine
        engine.semantics=SemanticRegistry(include_builtin_packs=False)
        from quorune.oracle_ir import register_generated_programs
        register_generated_programs(self.db,engine.semantics,tuple(self.db.iter_cards()),trust_level='provisional',
            capability_registry=self.registry,capability_profile='commander_review',promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,promote_exact_effect_programs=True,promote_exact_capability_declarations=True)
        return session

    def cast_observer(self,session):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs import bind_card_program_runtime
        engine=session.engine;source=self.add(engine,'Generic Dual Source Observer',zone='hand',ref='first-source')
        action=self.ready(session,source,{'U':1,'R':1})
        program=compile_best_available_card_program(self.db,self.db.lookup(source.printed_name),semantic_registry=engine.semantics,
            capability_registry=self.registry,capability_profile='commander_review')
        self.assertTrue(bind_card_program_runtime(program,capability_registry=self.registry,
            profile='commander_review')['strict_capability_ready'])
        before_hand=len(engine.state.players['A'].zones['hand']);self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
        self.assertEqual(before_hand,len(engine.state.players['A'].zones['hand']))
        self.assertEqual(1,sum(event.code=='stack.trigger' and event.details.get('source')==source.ref for event in engine.state.events))
        self.replay(session)
        return engine.state.cards[source.object_id]

    def finish_combat(self,session,*,pending_reload=False):
        reloaded=False
        for _ in range(80):
            engine=session.engine;decision=engine.state.pending_decision
            if not engine.state.stack and (engine.state.phase=='postcombat_main' or engine.state.step=='end_combat'):return session
            if pending_reload and not reloaded and any(item.context.get('event') in {'damage.dealt','damage.dealt.self','damage.received'} for item in engine.state.stack):
                session=self.replay(session,load=True);reloaded=True;continue
            self.assertIsNotNone(decision)
            if decision.kind=='priority':response={'action_id':'pass'}
            elif decision.kind=='combat.blockers':response={'action_id':'block','blocks':{}}
            elif decision.kind=='trigger.order':
                batch=engine.state.pending_trigger_batches[0]
                response={'action_id':'order','triggers':[item.ref for item in batch.items]}
            else:self.fail('Unexpected dual-source combat decision '+decision.kind)
            result = scenario.accepted_action(self, session.act, session.pending_principals()[0],response)
        self.fail('Dual-source combat did not finish')

    def test_trusted_dual_event_draws_only_for_each_actual_source_in_real_combat(self):
        from quorune.model import CombatState
        for index,mode in enumerate(('source','friendly','opponent','same_name')):
            with self.subTest(mode=mode):
                session=self.session(390001+index);engine=session.engine
                source=self.cast_observer(session)
                other=self.add(engine,'Generic Dual Source Observer' if mode=='same_name' else 'Generic Bound Body',
                    seat='B' if mode=='opponent' else 'A',ref='second-object')
                other.acquired_control_turn_count=-1
                attacker=source if mode=='source' else other
                active=attacker.controller;defender='C'
                engine.permissions.invalidate_current();engine.state.pending_decision=None
                engine.state.priority_player=None;engine.state.priority_passes=[]
                engine.state.active_player=active;engine.state.phase='combat';engine.state.step='declare_attackers'
                engine.state.phase_index=5;engine.state.combat=CombatState();engine._issue_attackers()
                self.checkpoint(session);hands={seat:len(engine.state.players[seat].zones['hand']) for seat in 'ABCD'}
                before=authoritative_state_hash(session.state)
                rejected=session.act('pilot:D',{'action_id':'attack','attackers':{attacker.ref:defender}})
                self.assertFalse(rejected.ok);self.assertEqual(before,authoritative_state_hash(session.state))
                accepted=session.act('pilot:'+active,{'action_id':'attack','attackers':{attacker.ref:defender}})
                self.assertTrue(accepted.ok,accepted.summary)
                session=self.finish_combat(session,pending_reload=mode in {'source','same_name'});engine=session.engine
                expected=1 if mode in {'source','same_name'} else 0
                self.assertEqual(hands['A']+expected,len(engine.state.players['A'].zones['hand']),mode)
                triggers=[event for event in engine.state.events if event.code=='stack.trigger' and event.details.get('source')==source.ref]
                self.assertEqual(1+int(mode=='source'),len(triggers),mode)
                for seat in 'BCD':self.assertEqual(hands[seat],len(engine.state.players[seat].zones['hand']))
                self.replay(session,load=True)

    def test_dual_event_noncombat_damage_is_excluded_through_real_activation(self):
        session=self.session(390010);engine=session.engine
        source=self.cast_observer(session)
        action=self.ready(session,source,{'R':1})
        self.checkpoint(session);hand_before=len(engine.state.players['A'].zones['hand'])
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':['B'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
        self.assertEqual(hand_before,len(engine.state.players['A'].zones['hand']))
        self.replay(session)

    def test_multiple_source_wound_observers_draw_once_each_after_actual_combat_in_apnap_order(self):
        from quorune.model import CombatState
        session=self.session(390011);engine=session.engine
        first=self.add(engine,'Generic Dual Wound Observer',ref='wound-A')
        second=self.add(engine,'Generic Dual Wound Observer',seat='B',ref='wound-B')
        third=self.add(engine,'Generic Dual Wound Observer',seat='C',ref='wound-C')
        first.acquired_control_turn_count=-1
        engine.permissions.invalidate_current();engine.state.pending_decision=None
        engine.state.active_player='A';engine.state.started=True;engine.state.phase='combat'
        engine.state.step='declare_attackers';engine.state.phase_index=5;engine.state.combat=CombatState()
        engine._issue_attackers();self.checkpoint(session)
        before={seat:len(engine.state.players[seat].zones['hand']) for seat in 'ABCD'}
        accepted=session.act('pilot:A',{'action_id':'attack','attackers':{first.ref:'B'}})
        self.assertTrue(accepted.ok,accepted.summary)
        for _ in range(40):
            decision=engine.state.pending_decision
            if decision.kind=='combat.blockers':
                accepted=session.act('pilot:B',{'action_id':'block','blocks':{second.ref:first.ref}})
            else:accepted=session.act(session.pending_principals()[0],{'action_id':'pass'})
            self.assertTrue(accepted.ok,accepted.summary)
            if len(engine.state.stack)==2 and all(item.context.get('event')=='damage.received' for item in engine.state.stack):break
        self.assertEqual(['A','B'],[item.controller for item in engine.state.stack])
        self.assertEqual([first.object_id,second.object_id],[item.source_object_id for item in engine.state.stack])
        resumed=self.replay(session,load=True);resumed=self.finish_combat(resumed);engine=resumed.engine
        for seat in 'ABCD':self.assertEqual(before[seat]+int(seat in 'AB'),len(engine.state.players[seat].zones['hand']))
        private_draws=[event for event in engine.state.events if event.code=='card.draw.private']
        decision_principals = set(resumed.pending_principals())
        for event in private_draws:
            for seat in 'ABCD':
                if seat == event.actor:
                    continue
                principal = 'pilot:' + seat
                packet = resumed.packet(principal, full=True)
                if principal in decision_principals:
                    decision = dict(packet['decision'])
                    self.assertIsInstance(decision.pop('cap'), str)
                    packet = {**packet, 'decision': decision}
                else:
                    self.assertIsNone(packet['decision'])
                packet_text = json.dumps(packet)
                for ref in event.details['objects']:
                    self.assertNotIn(ref, packet_text)
        self.replay(resumed)

    def test_created_dual_source_trigger_survives_real_ability_removal_response_and_replays(self):
        from quorune.model import CombatState
        session=self.session(390012);engine=session.engine;source=self.cast_observer(session)
        removal=self.add(engine,'Snakeform',zone='hand',ref='source-ability-removal')
        self.add(engine,'Island',ref='removal-island')
        self.add(engine,'Generic Bound Plains',ref='removal-plains-one')
        self.add(engine,'Generic Bound Plains',ref='removal-plains-two')
        engine.permissions.invalidate_current();engine.state.pending_decision=None
        engine.state.active_player='A';engine.state.phase='combat';engine.state.step='declare_attackers'
        engine.state.phase_index=5;engine.state.combat=CombatState();engine._issue_attackers();self.checkpoint(session)
        before=len(engine.state.players['A'].zones['hand'])
        accepted=session.act('pilot:A',{'action_id':'attack','attackers':{source.ref:'B'}})
        self.assertTrue(accepted.ok,accepted.summary)
        for _ in range(40):
            if any(item.context.get('event')=='damage.dealt' for item in engine.state.stack):break
            accepted=session.act(session.pending_principals()[0],{'action_id':'pass'})
            self.assertTrue(accepted.ok,accepted.summary)
        self.assertEqual(1,len(engine.state.stack))
        action=next(row for row in session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if row.get('card')==removal.ref)
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[source.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        resumed=self.replay(session,load=True);resumed=self.finish_combat(resumed)
        self.assertEqual(before+1,len(resumed.state.players['A'].zones['hand']))
        self.assertEqual(1,resumed.engine._numeric_stat(source.object_id,'power'))
        self.assertFalse(resumed.engine._effective_ability_fragments(resumed.state.cards[source.object_id]))
        self.replay(resumed)


class ResolutionPublicConditionRuntimeTests(unittest.TestCase):
    # Reuse the real trusted registration, command, checkpoint and replay harness.
    from test_bound_effect_programs import BoundEffectProgramRuntimeTests as _ActionHarness
    session = _ActionHarness.session
    add = _ActionHarness.add
    ready = _ActionHarness.ready
    checkpoint = _ActionHarness.checkpoint
    resolve = _ActionHarness.resolve
    replay = _ActionHarness.replay

    setUpClass = native_fixture.bound_native_database_setup(
        filename='resolution-conditions.sqlite3',
        sources=('bound-effect-program-cards.json', 'resolution-public-condition-cards.json'),
        deck_name='Generic Condition Deck',
        land_count=99,
    )

    tearDownClass = native_database_teardown()

    def test_original_numeric_entry_condition_uses_current_power_at_both_trigger_boundaries(self):
        # CR 603.4 checks at occurrence and again at resolution. Counters and
        # resolution-created buffs contribute to the current effective power.
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs import bind_card_program_runtime
        for mode in ('counter_true', 'foreign_false', 'response_removed'):
            session = self.session(357201 + ('counter_true', 'foreign_false', 'response_removed').index(mode))
            engine = session.engine
            source = self.add(engine, 'Beastbond Outcaster', zone='hand')
            body = self.add(engine, 'Hill Giant', seat='B' if mode == 'foreign_false' else 'A', ref='numeric-condition-body')
            if mode == 'counter_true':
                body.counters['+1/+1'] = 1
            buff = self.add(engine, 'Giant Growth', zone='hand') if mode == 'response_removed' else None
            removal = self.add(engine, 'Murder', zone='hand') if mode == 'response_removed' else None
            program = compile_best_available_card_program(self.db, self.db.lookup('Beastbond Outcaster'), semantic_registry=engine.semantics, capability_registry=self.registry, capability_profile='commander_review')
            self.assertTrue(bind_card_program_runtime(program, capability_registry=self.registry, profile='commander_review')['strict_capability_ready'])
            action = self.ready(session, buff or source, {'G': 3, 'B': 2, 'C': 3})
            self.checkpoint(session)
            if buff is not None:
                accepted = session.act('pilot:A', {'action_id': action['id'], 'targets': [body.ref], 'pay': 'auto'})
                self.assertTrue(accepted.ok, accepted.summary)
                self.resolve(session)
                self.assertEqual(6, engine._numeric_stat(body.object_id, 'power'))
                while session.pending_principals()[0] != 'pilot:A':
                    self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
                action = next(a for a in session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions'] if a.get('card') == source.ref)
            draws = len(session.state.players['A'].zones['hand'])
            accepted = session.act('pilot:A', {'action_id': action['id'], 'pay': 'auto'})
            self.assertTrue(accepted.ok, accepted.summary)
            if removal is not None:
                for _ in range(8):
                    if any(item.kind == 'triggered_ability' for item in session.state.stack):
                        break
                    self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
                self.assertTrue(any(item.kind == 'triggered_ability' for item in session.state.stack))
                while session.pending_principals()[0] != 'pilot:A':
                    self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
                response = next(a for a in session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions'] if a.get('card') == removal.ref)
                accepted = session.act('pilot:A', {'action_id': response['id'], 'targets': [body.ref], 'pay': 'auto'})
                self.assertTrue(accepted.ok, accepted.summary)
            self.resolve(session)
            expected = draws if mode == 'counter_true' else draws - 2 if removal is not None else draws - 1
            self.assertEqual(expected, len(session.state.players['A'].zones['hand']))
            projected = json.dumps(session.packet('pilot:D', full=True)['state'])
            for oid in session.state.players['A'].zones['hand']:
                if oid not in {source.object_id, buff.object_id if buff else '', removal.object_id if removal else ''}:
                    self.assertNotIn(session.state.cards[oid].ref, projected)
            self.replay(session, load=True)

    def test_numeric_resolution_uses_current_stats_and_condition_omission_mutant_is_killed(self):
        session = self.session(357204)
        engine = session.engine
        body = self.add(engine, 'Hill Giant', ref='resolution-number-body')
        body.counters['+1/+1'] = 1
        source = self.add(engine, 'Generic Numeric Resolution Draw', zone='hand')
        action = self.ready(session, source, {'G': 1})
        self.checkpoint(session)
        before = len(session.state.players['A'].zones['hand'])
        accepted = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': action['id'], 'pay': 'auto'})
        self.resolve(session)
        self.assertEqual(before, len(session.state.players['A'].zones['hand']))
        self.replay(session, load=True)
        source = self.add(engine, 'Generic Numeric Resolution Draw', zone='hand', ref='mutated-numeric-condition')
        action = self.ready(session, source, {'G': 1})
        before = len(session.state.players['A'].zones['hand'])
        accepted = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': action['id'], 'pay': 'auto'})
        with patch.object(engine, '_fixed_public_state_condition_holds', return_value=False):
            self.resolve(session)
        with self.assertRaises(AssertionError):
            self.assertEqual(before, len(session.state.players['A'].zones['hand']))

    def test_original_beanstalk_entry_and_own_large_spell_keep_distinct_subscriptions_and_replay(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs import bind_card_program_runtime
        session = self.session(357301)
        engine = session.engine
        source = self.add(engine, 'Up the Beanstalk', zone='hand')
        small = self.add(engine, 'Hill Giant', zone='hand', ref='small-spell')
        large = self.add(engine, 'Craw Wurm', zone='hand', ref='large-spell')
        foreign = self.add(engine, "Jace's Ingenuity", seat='B', zone='hand', ref='foreign-large-spell')
        program = compile_best_available_card_program(self.db, self.db.lookup('Up the Beanstalk'), semantic_registry=engine.semantics, capability_registry=self.registry, capability_profile='commander_review')
        self.assertTrue(bind_card_program_runtime(program, capability_registry=self.registry, profile='commander_review')['strict_capability_ready'])
        action = self.ready(session, source, {'G': 5, 'R': 1, 'C': 12})
        session.state.players['B'].mana_pool.update({'U': 2, 'C': 3})
        self.checkpoint(session)
        before = len(session.state.players['A'].zones['hand'])
        accepted = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': action['id'], 'pay': 'auto'})
        self.resolve(session)
        self.assertEqual(before, len(session.state.players['A'].zones['hand']))
        for card, expected_draw in ((small, 0), (large, 1)):
            while session.pending_principals()[0] != 'pilot:A':
                self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
            action = next(a for a in session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions'] if a.get('card') == card.ref)
            before = len(session.state.players['A'].zones['hand'])
            accepted = session.act('pilot:A', {'action_id': action['id'], 'pay': 'auto'})
            self.assertTrue(accepted.ok, accepted.summary)
            self.resolve(session)
            self.assertEqual(before - 1 + expected_draw, len(session.state.players['A'].zones['hand']))
        while session.pending_principals()[0] != 'pilot:B':
            self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
        action = next(a for a in session.packet('pilot:B', full=True)['decision']['ctx']['legal']['actions'] if a.get('card') == foreign.ref)
        before = len(session.state.players['A'].zones['hand'])
        accepted = scenario.accepted_action(self, session.act, 'pilot:B', {'action_id': action['id'], 'pay': 'auto'})
        self.resolve(session)
        self.assertEqual(before, len(session.state.players['A'].zones['hand']))
        projected = json.dumps(session.packet('pilot:D', full=True)['state'])
        for oid in session.state.players['A'].zones['hand']:
            self.assertNotIn(session.state.cards[oid].ref, projected)
        self.replay(session, load=True)

    def test_qualified_pair_actual_entry_and_death_draw_only_for_source_controller(self):
        session = self.session(357302)
        engine = session.engine
        source = self.add(engine, 'Generic Qualified Entry Death Draw', zone='hand')
        own = self.add(engine, 'Hill Giant', zone='hand', ref='pair-own')
        foreign = self.add(engine, 'Generic Bound Body', seat='B', ref='pair-foreign')
        removal = self.add(engine, 'Murder', zone='hand')
        action = self.ready(session, source, {'G': 1, 'R': 1, 'B': 2, 'C': 4})
        self.checkpoint(session)
        accepted = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': action['id'], 'pay': 'auto'})
        self.resolve(session)
        while session.pending_principals()[0] != 'pilot:A':
            self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
        action = next(a for a in session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions'] if a.get('card') == own.ref)
        before = len(session.state.players['A'].zones['hand'])
        accepted = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': action['id'], 'pay': 'auto'})
        self.resolve(session)
        self.assertEqual(before, len(session.state.players['A'].zones['hand']))
        while session.pending_principals()[0] != 'pilot:A':
            self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
        action = next(a for a in session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions'] if a.get('card') == removal.ref)
        before = len(session.state.players['A'].zones['hand'])
        accepted = session.act('pilot:A', {'action_id': action['id'], 'targets': [own.ref], 'pay': 'auto'})
        self.assertTrue(accepted.ok, accepted.summary)
        self.resolve(session)
        self.assertEqual(before, len(session.state.players['A'].zones['hand']))
        self.replay(session, load=True)
        before = len(session.state.players['A'].zones['hand'])
        engine.apply_effect({'op': 'destroy', 'card': foreign.ref}, actor='A')
        self.resolve(session)
        self.assertEqual(before, len(session.state.players['A'].zones['hand']))

    def test_trusted_prefix_changes_condition_before_private_result_and_replay(self):
        session = self.session(4821001)
        engine = session.engine
        source = self.add(engine, "Generic Condition Treasure Draw", zone="hand")
        action = self.ready(session, source, {"G": 1})
        before = authoritative_state_hash(session.state)
        rejected = session.act("pilot:B", {"action_id": action["id"], "pay": "auto"})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.checkpoint(session)
        draws = sum(event.code == "card.draw" for event in session.state.events)
        hand_before = set(engine.state.players["A"].zones["hand"])
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertIsNone(self.resolve(session))
        tokens = [card for card in session.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual(1, len(tokens))
        self.assertEqual(1, sum(event.code == "card.draw" for event in session.state.events) - draws)
        drawn_ids = set(engine.state.players["A"].zones["hand"]) - hand_before
        self.assertEqual(1, len(drawn_ids))
        drawn_ref = engine.state.cards[next(iter(drawn_ids))].ref
        self.assertIn(drawn_ref, json.dumps(session.packet("pilot:A", full=True)))
        for seat in "BCD":
            self.assertNotIn(drawn_ref, json.dumps(session.packet(f"pilot:{seat}", full=True)))
        self.replay(session, load=True)
        # A condition cached before the prefix would miss the draw.
        source = self.add(engine, "Generic Condition Treasure Draw", zone="hand", ref="mutant-condition")
        action = self.ready(session, source, {"G": 1})
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        draws = sum(event.code == "card.draw" for event in session.state.events)
        with patch.object(engine, "_fixed_public_state_condition_holds", return_value=False):
            self.resolve(session)
        self.assertEqual(0, sum(event.code == "card.draw" for event in session.state.events) - draws)

    def test_trusted_death_prefix_updates_history_before_condition_and_replays(self):
        session = self.session(4821002)
        engine = session.engine
        source = self.add(engine, "Generic Condition Death Draw", zone="hand")
        target = self.add(engine, "Generic Bound Body", seat="B", ref="death-recipient")
        action = self.ready(session, source, {"B": 1})
        self.assertIn(target.ref, action["target_schema"]["legal_refs"])
        self.checkpoint(session)
        draws = sum(event.code == "card.draw" for event in session.state.events)
        result = session.act("pilot:A", {"action_id": action["id"], "targets": [target.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", engine.state.cards[target.object_id].zone)
        self.assertEqual(1, sum(event.code == "card.draw" for event in session.state.events) - draws)
        self.assertEqual(1, sum(event.kind == "creature_died" for event in engine.state.turn_history.events))
        self.replay(session, load=True)

    def test_private_conditional_scry_resumes_without_repeating_prefix(self):
        session = self.session(4821003)
        engine = session.engine
        self.add(engine, "Generic Bound Mentor", ref="artifact-condition")
        source = self.add(engine, "Generic Condition Draw Scry", zone="hand")
        action = self.ready(session, source, {"U": 1})
        self.checkpoint(session)
        draws = sum(event.code == "card.draw" for event in session.state.events)
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        decision = self.resolve(session)
        self.assertEqual("semantic.choice", decision.kind)
        self.assertEqual(1, sum(event.code == "card.draw" for event in engine.state.events) - draws)
        refs = tuple(engine.state.cards[object_id].ref for object_id in reversed(engine.state.players["A"].zones["library"][-2:]))
        for seat in "BCD":
            self.assertTrue(all(ref not in json.dumps(session.packet(f"pilot:{seat}", full=True)) for ref in refs))
        session = self.replay(session, load=True)
        before = authoritative_state_hash(session.state)
        rejected = session.act("pilot:A", {"action_id": "choose", "cards": {"top": [refs[0]], "bottom": []}})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = session.act("pilot:A", {"action_id": "choose", "cards": {"top": list(refs), "bottom": []}})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(1, sum(event.code == "card.draw" for event in session.state.events) - draws)
        self.replay(session, load=True)

    def test_trusted_activation_checks_resolution_controller_and_false_result(self):
        session = self.session(4821004)
        engine = session.engine
        source = self.add(engine, "Generic Condition Activated Draw")
        action = self.ready(session, source, {})
        self.checkpoint(session)
        life_before = engine.state.players["A"].life
        draws = sum(event.code == "card.draw" for event in session.state.events)
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertIsNone(self.resolve(session))
        self.assertTrue(engine.state.cards[source.object_id].tapped)
        self.assertEqual(life_before, engine.state.players["A"].life)
        self.assertEqual(1, sum(event.code == "card.draw" for event in session.state.events) - draws)
        self.replay(session, load=True)

    def test_trusted_sacrificed_source_uses_ability_controller_not_graveyard_owner(self):
        session = self.session(4821005)
        engine = session.engine
        source = self.add(engine, "Generic Condition Sacrificed Draw")
        source.owner = "B"
        self.add(engine, "Generic Bound Mentor", ref="resolver-artifact")
        action = self.ready(session, source, {"C": 1})
        self.checkpoint(session)
        life_before = engine.state.players["A"].life
        draws = sum(event.code == "card.draw" for event in session.state.events)
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        departed = engine.state.cards[source.object_id]
        self.assertEqual("graveyard", departed.zone)
        self.assertEqual("B", departed.controller)
        self.assertEqual("A", engine.state.stack[-1].controller)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(life_before + 3, engine.state.players["A"].life)
        self.assertEqual(1, sum(event.code == "card.draw" for event in session.state.events) - draws)
        self.replay(session, load=True)

    def test_existing_reanimation_leaf_composes_with_token_result_and_replays(self):
        session = self.session(4821006)
        engine = session.engine
        source = self.add(engine, "Generic Composed Return Food", zone="hand")
        target = self.add(engine, "Generic Bound Body", zone="graveyard", ref="return-recipient")
        incarnation = target.logical_object_id
        action = self.ready(session, source, {"W": 1})
        self.assertIn(target.ref, action["target_schema"]["legal_refs"])
        self.checkpoint(session)
        result = session.act("pilot:A", {"action_id": action["id"], "targets": [target.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        returned = engine.state.cards[target.object_id]
        self.assertEqual("battlefield", returned.zone)
        self.assertNotEqual(incarnation, returned.logical_object_id)
        self.assertEqual("A", returned.controller)
        foods = [card for card in engine.state.cards.values() if card.is_token and card.zone == "battlefield"
                 and "food" in engine._type_parts(engine._effective_card_data(card)["type_line"])[1]]
        self.assertEqual(1, len(foods))
        self.replay(session, load=True)

    def test_trusted_subtype_condition_counts_noncreature_kindred_and_replays(self):
        session = self.session(4821007)
        engine = session.engine
        self.add(engine, "Generic Condition Kindred Faerie", ref="kindred-faerie")
        source = self.add(engine, "Generic Condition Faerie Draw", zone="hand")
        target = self.add(engine, "Generic Bound Body", ref="faerie-test-target")
        action = self.ready(session, source, {"B": 1})
        self.checkpoint(session)
        draws = sum(event.code == "card.draw" for event in session.state.events)
        result = session.act("pilot:A", {"action_id": action["id"], "targets": [target.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(1, engine._numeric_stat(target.object_id, "power"))
        self.assertEqual(1, sum(event.code == "card.draw" for event in session.state.events) - draws)
        self.replay(session, load=True)


class PublicAlternativeNativeTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.bound_native_database_setup(
        filename="public-alternatives.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "resolution-public-condition-cards.json",
            "public-condition-surface-cards.json",
            "public-condition-self-replacement-cards.json",
            "controlled-artifact-tap-exile-cards.json",
        ),
        deck_name="Public Alternatives",
        land_count=32,
    )

    def test_actual_dispatch_checks_the_current_controller_count_and_taps_before_exile(self):
        # CR 109.5, 608.2b/c/h and the original ruling distinguish the locked
        # target from the public artifact count read after the tap.
        from quorune.zone_transitions import ZoneTransitionOwner

        cases = (
            ("two", 2, None, False, "battlefield", True),
            ("three", 3, None, False, "exile", True),
            ("already tapped", 3, None, True, "exile", False),
            ("artifact removed", 3, "Disenchant", False, "battlefield", True),
            ("target removed", 3, "Unsummon", False, "hand", False),
        )
        for i, (name, count, response_name, initially_tapped, destination, changed_tap) in enumerate(cases):
            with self.subTest(name=name):
                session = self.session(60823001 + i)
                source = self.add(session.engine, "Dispatch", zone="hand")
                target = self.add(session.engine, "Grizzly Bears", seat="C", ref="dispatch-target")
                target.tapped = initially_tapped
                artifacts = [self.add(session.engine, "Memnite", ref=f"dispatch-artifact-{j}")
                             for j in range(count)]
                self.add(session.engine, "Memnite", seat="D", ref="dispatch-foreign-artifact")
                private = self.add(session.engine, "Generic Bound Growth", seat="D", zone="hand",
                                   ref="dispatch-private-hand")
                response = (self.add(session.engine, response_name, seat="B", zone="hand")
                            if response_name else None)
                self.assert_closed(session, source)
                self.prepare(session, mana={"W": 1})
                session.state.players["B"].mana_pool.update({"W": 1, "C": 1, "U": 1})
                self.checkpoint(session)
                self.cast(session, "A", source, [target.ref])
                if response:
                    self.assert_closed(session, response)
                    subject = artifacts[-1] if response_name == "Disenchant" else target
                    self.cast(session, "B", response, [subject.ref])
                    self.resolve_top(session)
                observed_tapped = []
                move = ZoneTransitionOwner.move_card

                def observe_exile(owner, object_id, next_zone, **kwargs):
                    if object_id == target.object_id and next_zone == "exile":
                        observed_tapped.append(owner.state.cards[object_id].tapped)
                    return move(owner, object_id, next_zone, **kwargs)

                with patch.object(ZoneTransitionOwner, "move_card", observe_exile):
                    self.assertIsNone(self.resolve(session))
                self.assertEqual([True] if destination == "exile" else [], observed_tapped)
                self.assertEqual(destination, session.state.cards[target.object_id].zone)
                if destination == "battlefield":
                    self.assertTrue(session.state.cards[target.object_id].tapped)
                target_events = [event.code for event in session.state.events
                                 if target.object_id in event.changed_objects]
                self.assertEqual(int(changed_tap), target_events.count("permanent.tap"))
                for seat in "ABC":
                    self.assertNotIn(private.ref, json.dumps(session.packet("pilot:" + seat, full=True)))
                self.replay(session, load=True)

    def test_actual_cosmos_elixir_takes_only_one_branch_at_the_starting_life_boundary(self):
        for initial_life in (37, 38):
            with self.subTest(initial_life=initial_life):
                session = self.session(716001)
                session.state.config.semantic_policy = "trusted_only"
                session.state.config.starting_life = 37
                for seat in "ABCD":
                    session.state.players[seat].life = 37
                session.state.players["A"].life = initial_life
                source = self.add(session.engine, "Cosmos Elixir")
                scenario.prepare_checkpoint(self, session, source)
                self.until(session, lambda game: any(
                    item.source_object_id == source.object_id for item in game.state.stack
                ))
                before = set(session.state.players["A"].zones["hand"])
                session = self.replay(session, load=True)
                self.assertIsNone(self.resolve(session))
                drawn = set(session.state.players["A"].zones["hand"]) - before
                self.assertEqual(39 if initial_life == 37 else 38, session.state.players["A"].life)
                self.assertEqual(int(initial_life == 38), len(drawn))
                for object_id in drawn:
                    self.assertNotIn(session.state.cards[object_id].ref, json.dumps(
                        session.packet("pilot:D", full=True)["state"],
                    ))
                self.replay(session, load=True)

    def test_actual_gravelighter_draws_after_a_response_or_commits_one_apnap_sacrifice(self):
        for response in (False, True):
            with self.subTest(response=response):
                session = self.session(716002)
                session.state.config.semantic_policy = "trusted_only"
                source = self.add(session.engine, "Gravelighter", zone="hand")
                removal = self.add(session.engine, "Murder", seat="B", zone="hand")
                bodies = {seat: self.add(session.engine, "Generic Bound Body", seat=seat,
                                         ref=f"gravelighter-{seat}") for seat in "ABCD"}
                self.assert_closed(session, source)
                self.assert_closed(session, removal)
                self.prepare(session, mana={"C": 2, "B": 1})
                session.state.players["B"].mana_pool.update({"C": 1, "B": 2})
                self.checkpoint(session)
                self.cast(session, "A", source)
                self.resolve_top(session)
                trigger, = session.state.stack
                self.assertEqual(source.object_id, trigger.source_object_id)
                hand = len(session.state.players["A"].zones["hand"])
                if response:
                    self.cast(session, "B", removal, [bodies["D"].ref])
                    self.resolve_top(session)
                    self.assertIsNone(self.resolve(session))
                    self.assertEqual(hand + 1, len(session.state.players["A"].zones["hand"]))
                    self.assertEqual(["battlefield"] * 3 + ["graveyard"], [
                        session.state.cards[card.object_id].zone for card in bodies.values()
                    ])
                else:
                    self.assertIsNotNone(self.resolve(session))
                    before = authoritative_state_hash(session.state)
                    wrong = {"action_id": "choose", "cards": [bodies["B"].ref]}
                    self.assertFalse(session.act("pilot:B", wrong).ok)
                    self.assertFalse(session.act("pilot:A", wrong).ok)
                    self.assertEqual(before, authoritative_state_hash(session.state))
                    for seat, card in bodies.items():
                        self.assertEqual([f"pilot:{seat}"], list(session.pending_principals()))
                        for other in set("ABCD") - {seat}:
                            self.assertIsNone(session.packet(f"pilot:{other}", full=True)["decision"])
                        result = session.act(f"pilot:{seat}", {"action_id": "choose", "cards": [card.ref]})
                        self.assertTrue(result.ok, result.summary)
                        if seat != "D":
                            self.assertTrue(all(session.state.cards[row.object_id].zone == "battlefield"
                                                for row in bodies.values()))
                        if seat == "A":
                            session = self.replay(session, load=True)
                    self.assertEqual(hand, len(session.state.players["A"].zones["hand"]))
                    self.assertTrue(all(session.state.cards[row.object_id].zone == "graveyard"
                                        for row in bodies.values()))
                self.assertEqual("battlefield", session.state.cards[source.object_id].zone)
                self.replay(session, load=True)

    def test_targeted_mill_prefix_changes_the_branch_before_private_draw(self):
        session = self.session(716003)
        session.state.config.semantic_policy = "trusted_only"
        source = self.add(session.engine, "Generic Public Alternative Mill", zone="hand")
        self.assert_closed(session, source)
        for object_id in tuple(session.state.players["B"].zones["library"][-17:]):
            session.engine.move_card(object_id, "graveyard", log=False)
        self.assertEqual(17, len(session.state.players["B"].zones["graveyard"]))
        scenario.prepare_checkpoint(self, session, mana={"U": 1})
        hand = len(session.state.players["A"].zones["hand"])
        self.cast(session, "A", source, ["B"])
        self.assertIsNone(self.resolve(session))
        self.assertEqual(20, len(session.state.players["B"].zones["graveyard"]))
        self.assertEqual(hand + 2, len(session.state.players["A"].zones["hand"]))
        self.replay(session, load=True)

    def test_pit_keeper_rechecks_its_graveyard_count_with_the_target_still_legal(self):
        session = self.session(716004)
        source = self.add(session.engine, "Pit Keeper", zone="hand")
        target = self.add(session.engine, "Elite Vanguard", zone="graveyard")
        removed = self.add(session.engine, "Frost Lynx", zone="graveyard")
        self.add(session.engine, "Wandering Ones", zone="graveyard")
        self.add(session.engine, "Ornithopter", zone="graveyard")
        self.add(session.engine, "Island", zone="graveyard")
        foreign = self.add(session.engine, "Young Wolf", seat="B", zone="graveyard")
        response = self.add(session.engine, "Cremate", seat="B", zone="hand")
        self.assert_closed(session, source)
        self.prepare(session, mana={"C": 1, "B": 1})
        session.state.players["B"].mana_pool["B"] = 1
        self.checkpoint(session)
        self.cast(session, "A", source)
        self.resolve_top(session)
        self.assertEqual("semantic.target", session.state.pending_decision.kind)
        before = authoritative_state_hash(session.state)
        invalid = session.act("pilot:A", {"action_id": "choose", "targets": [foreign.ref]})
        self.assertFalse(invalid.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.target(session, "A", [target.ref])
        reduced = self.replay(session, load=True)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        accepted = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "choice": "apply"})
        self.assertEqual("hand", session.state.cards[target.object_id].zone)
        self.replay(session, load=True)

        self.cast(reduced, "B", response, [removed.ref])
        self.resolve_top(reduced)
        self.assertEqual("exile", reduced.state.cards[removed.object_id].zone)
        self.assertIsNone(self.resolve(reduced))
        self.assertEqual("graveyard", reduced.state.cards[target.object_id].zone)
        self.replay(reduced, load=True)

    def test_oversold_cemetery_checks_the_own_upkeep_boundary(self):
        from quorune.engine import TURN_STEPS

        for fourth in (False, True):
            with self.subTest(fourth=fourth):
                session = self.session(716005 + int(fourth))
                source = self.add(session.engine, "Oversold Cemetery", seat="B")
                target = self.add(session.engine, "Elite Vanguard", seat="B", zone="graveyard")
                self.add(session.engine, "Ornithopter", seat="B", zone="graveyard")
                self.add(session.engine, "Frost Lynx", seat="B", zone="graveyard")
                self.add(session.engine, "Wandering Ones" if fourth else "Island", seat="B", zone="graveyard")
                self.add(session.engine, "Wandering Ones", zone="graveyard", ref="cemetery-foreign-creature")
                self.assert_closed(session, source)
                for object_id in tuple(session.state.players["A"].zones["hand"])[7:]:
                    session.engine.move_card(object_id, "library", log=False)
                self.prepare(session)
                session.state.phase = "ending"
                session.state.step = "end_step"
                session.state.phase_index = TURN_STEPS.index(("ending", "end_step"))
                self.checkpoint(session)
                self.until(session, lambda game: game.state.active_player == "B" and game.state.step == "upkeep")
                if fourth:
                    self.target(session, "B", [target.ref])
                    self.assertEqual("semantic.choice", self.resolve(session).kind)
                    result = session.act("pilot:B", {"action_id": "choose", "choice": "apply"})
                    self.assertTrue(result.ok, result.summary)
                self.assertFalse(session.state.stack)
                self.assertEqual("hand" if fourth else "graveyard", session.state.cards[target.object_id].zone)
                self.replay(session, load=True)

    def test_descend_exiles_creatures_then_counts_distinct_graveyard_types(self):
        for fourth in (False, True):
            with self.subTest(fourth=fourth):
                session = self.session(716007 + int(fourth))
                source = self.add(session.engine, "Descend upon the Sinful", zone="hand")
                self.add(session.engine, "Ornithopter", zone="graveyard")
                self.add(session.engine, "Island", zone="graveyard")
                self.add(session.engine, "Wandering Ones", zone="graveyard")
                self.add(session.engine, "Cremate" if fourth else "Frost Lynx", zone="graveyard")
                creatures = [self.add(session.engine, "Generic Bound Body", seat=seat, ref=f"descend-creature-{seat}")
                             for seat in "ABC"]
                scenario.prepare_checkpoint(self, session, source, mana={"C": 4, "W": 2})
                self.cast(session, "A", source)
                self.assertIsNone(self.resolve(session))
                self.assertEqual(["exile"] * 3, [session.state.cards[card.object_id].zone for card in creatures])
                self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
                angels = [card for card in session.state.cards.values() if card.is_token and card.zone == "battlefield"]
                self.assertEqual(int(fourth), len(angels))
                if fourth:
                    angel, = angels
                    self.assertEqual(("Angel Token", "A"), (angel.printed_name, angel.controller))
                    self.assertEqual((4, 4), tuple(session.engine._numeric_stat(angel.object_id, stat) for stat in ("power", "toughness")))
                    self.assertIn("flying", session.engine._combat_keywords(angel))
                self.replay(session, load=True)

    def test_inga_counts_a_third_death_after_the_trigger_is_queued(self):
        session = self.session(716009)
        source = self.add(session.engine, "Inga Rune-Eyes")
        first_body = self.add(session.engine, "Elite Vanguard", seat="D")
        last_body = self.add(session.engine, "Wandering Ones", seat="C")
        first_shock = self.add(session.engine, "Shock", seat="B", zone="hand", ref="inga-before-death")
        murder = self.add(session.engine, "Murder", seat="B", zone="hand")
        last_shock = self.add(session.engine, "Shock", seat="C", zone="hand", ref="inga-after-death")
        self.assert_closed(session, source)
        self.prepare(session)
        session.state.players["B"].mana_pool.update({"R": 1, "C": 1, "B": 2})
        session.state.players["C"].mana_pool["R"] = 1
        self.checkpoint(session)
        self.cast(session, "B", first_shock, [first_body.ref])
        self.resolve_top(session)
        self.cast(session, "B", murder, [source.ref])
        self.resolve_top(session)
        trigger, = session.state.stack
        self.assertEqual(source.object_id, trigger.source_object_id)
        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
        before = set(session.state.players["A"].zones["hand"])
        response = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(before, set(session.state.players["A"].zones["hand"]))

        self.cast(response, "C", last_shock, [last_body.ref])
        self.resolve_top(response)
        self.assertEqual("graveyard", response.state.cards[last_body.object_id].zone)
        self.assertIsNone(self.resolve(response))
        drawn = set(response.state.players["A"].zones["hand"]) - before
        self.assertEqual(3, len(drawn))
        opponent_state = json.dumps(response.packet("pilot:D", full=True)["state"])
        for object_id in drawn:
            self.assertNotIn(response.state.cards[object_id].ref, opponent_state)
        self.replay(response, load=True)

    def test_idle_thoughts_pays_with_a_nonempty_hand_and_checks_at_resolution(self):
        session = self.session(716010)
        source = self.add(session.engine, "Idle Thoughts")
        last = self.add(session.engine, "Unsummon", zone="hand")
        island = self.add(session.engine, "Island")
        recipient = self.add(session.engine, "Elite Vanguard", seat="B")
        for object_id in tuple(session.state.players["A"].zones["hand"]):
            if object_id != last.object_id:
                session.engine.move_card(object_id, "library", log=False)
        scenario.prepare_checkpoint(self, session, source, mana={"C": 2})
        action, = [row for row in session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                   if row["id"].startswith(f"activate:{source.ref}:")]
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        empty_at_resolution = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual([last.object_id], session.state.players["A"].zones["hand"])

        self.priority(empty_at_resolution, "A")
        mana, = [row for row in empty_at_resolution.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                 if row["id"].startswith(f"activate:{island.ref}:")]
        paid = scenario.accepted_action(self, empty_at_resolution.act, "pilot:A", {"action_id": mana["id"]})
        self.cast(empty_at_resolution, "A", last, [recipient.ref])
        self.resolve_top(empty_at_resolution)
        self.assertFalse(empty_at_resolution.state.players["A"].zones["hand"])
        self.assertIsNone(self.resolve(empty_at_resolution))
        drawn, = empty_at_resolution.state.players["A"].zones["hand"]
        self.assertNotEqual(last.object_id, drawn)
        self.replay(empty_at_resolution, load=True)



    def test_exact_fated_copy_prefix_closes_both_independent_results(self):
        from quorune.token_copy_recipes import TokenCopyRecipeSpec
        from test_controller_creature_keyword_absence import register_card

        original = self.db.lookup("Fated Infatuation", fuzzy=False)
        report, semantics = register_card(self.db, self.registry, "Fated Infatuation")
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        self.assertEqual("capability_closed", report["trust_basis"])
        program, = semantics.programs_for_oracle(original.oracle_id)
        self.assertEqual(
            {"zones": ["battlefield"], "categories": ["permanent"], "count": 1,
             "types_any": ["creature"], "controller_relation": "you"},
            program.target_schema,
        )
        copy_token, condition = program.effects
        self.assertEqual(TokenCopyRecipeSpec("target").to_dict(), copy_token["copy_spec"])
        self.assertEqual(1, copy_token["quantity"])
        self.assertEqual("controller_turn", condition["condition"]["kind"])
        self.assertEqual([{"op": "scry", "player": "$controller", "count": 2}], condition["effects"])
        self.assertTrue({"token.creation.fixed_copy", "library.scry.fixed_controller",
                         RESOLUTION_CONDITION_CAPABILITY, "target.revalidate_resolution"}
                        <= set(program.capability_dependencies))
        for prefix in (
            {**copy_token, "copy_spec": TokenCopyRecipeSpec("source").to_dict()},
            {**copy_token, "quantity": True},
            {**copy_token, "quantity": 0},
        ):
            with self.subTest(prefix=prefix):
                self.assertFalse(capability_dependencies_for_node(
                    effects=(prefix, condition), target_schema=program.target_schema, mechanic_ids=program.coverage,
                ))
        with patch("quorune.rules.token_creation_capability_shapes._copy_recipe_capabilities", return_value=()):
            omitted, _ = register_card(self.db, self.registry, "Fated Infatuation")
            self.assertFalse(omitted["strict_capability_ready"], omitted)

    def test_actual_fated_creates_once_before_its_private_scry_and_replays(self):
        game = self.session(7012201)
        spell = self.add(game.engine, "Fated Infatuation", zone="hand")
        model = self.add(game.engine, "Grizzly Bears", ref="fated-own-model")
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, spell, mana={"U": 3})
        library = game.state.players["A"].zones["library"]
        looked = tuple(game.state.cards[oid].ref for oid in reversed(library[-2:]))
        self.cast(game, "A", spell, [model.ref])
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        created, = [event for event in game.state.events if event.code == "token.create"]
        token, = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual((1, [token.ref]), (created.details["base_quantity"], created.details["objects"]))
        self.assertEqual(("A", "Grizzly Bears"), (token.controller, game.engine._effective_card_data(token)["name"]))
        self.assertFalse(any(event.code == "library.scry" for event in game.state.events))
        self.assertTrue(all(ref in json.dumps(game.packet("pilot:A", full=True)["decision"]) for ref in looked))
        for seat in "BCD":
            packet = game.packet(f"pilot:{seat}", full=True)
            self.assertIsNone(packet["decision"])
            self.assertTrue(all(ref not in json.dumps(packet) for ref in looked))
        game = self.replay(game, load=True)
        before = authoritative_state_hash(game.state)
        choose = {"action_id": "choose", "cards": {"top": [looked[1]], "bottom": [looked[0]]}}
        for seat, response in (("B", choose), ("A", {"action_id": "choose", "cards": {"top": [looked[0]], "bottom": []}})):
            self.assertFalse(game.act(f"pilot:{seat}", response).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        result = scenario.accepted_action(self, game.act, "pilot:A", choose)
        self.assertIsNone(self.resolve(game))
        library = game.state.players["A"].zones["library"]
        self.assertEqual((looked[0], looked[1]), (game.state.cards[library[0]].ref, game.state.cards[library[-1]].ref))
        self.assertEqual(["token.create", "library.scry"], [
            event.code for event in game.state.events if event.code in {"token.create", "library.scry"}
        ])
        self.replay(game, load=True)

    def test_actual_fated_other_turn_still_creates_the_copy_without_scry(self):
        game = self.session(7012202)
        spell = self.add(game.engine, "Fated Infatuation", zone="hand")
        model = self.add(game.engine, "Grizzly Bears", ref="fated-off-turn-model")
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, spell, actor="A", active="B", mana={"U": 3})
        library = tuple(game.state.players["A"].zones["library"])
        self.cast(game, "A", spell, [model.ref])
        self.assertIsNone(self.resolve(game))
        token, = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual(("A", "A"), (token.owner, token.controller))
        self.assertEqual("Grizzly Bears", game.engine._effective_card_data(token)["name"])
        self.assertEqual(library, tuple(game.state.players["A"].zones["library"]))
        self.assertFalse(any(event.code == "library.scry" for event in game.state.events))
        self.replay(game, load=True)

    def test_fated_offer_and_resolution_require_its_own_still_legal_creature(self):
        for own_model in (False, True):
            with self.subTest(own_model=own_model):
                game = self.session(7012203 + int(own_model))
                spell = self.add(game.engine, "Fated Infatuation", zone="hand")
                foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="fated-foreign-creature")
                game.state.config.semantic_policy = "trusted_only"
                self.assert_closed(game, spell)
                if own_model:
                    model = self.add(game.engine, "Young Wolf", ref="fated-lost-creature")
                    bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                    self.assert_closed(game, bounce)
                    game.state.players["B"].mana_pool.update({"U": 1})
                scenario.prepare_checkpoint(self, game, mana={"U": 3})
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                offers = [row for row in actions if row["id"] == f"cast:{spell.ref}"]
                if not own_model:
                    self.assertEqual([], offers)
                    continue
                action, = offers
                before = authoritative_state_hash(game.state)
                invalid = game.act("pilot:A", {"action_id": action["id"], "targets": [foreign.ref], "pay": "auto"})
                self.assertFalse(invalid.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.cast(game, "A", spell, [model.ref])
                self.cast(game, "B", bounce, [model.ref])
                self.assertIsNone(self.resolve(game))
                self.assertEqual("hand", game.state.cards[model.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.assertFalse(any(event.code in {"token.create", "library.scry"} for event in game.state.events))
                self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
                self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()


class TurnLifeGainDrawTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        sources = {
            "bound-effect-program-cards.json": {"Generic Bound Commander", "Generic Bound Plains"},
            "resolution-public-condition-cards.json": {"Haliya, Guided by Light"},
            "life-gain-prohibition-cards.json": {"Boon Reflection", "Knight of Dusk's Shadow", "Revitalize"},
            "activation-restriction-material-cards.json": {"Memnite", "Lightning Bolt", "Unsummon", "Island"},
            "activation-result-views-cards.json": {"Mountain"},
        }
        for filename, names in sources.items():
            data = read_card_fixture(ROOT / "tests/fixtures" / filename)
            cards = [row for row in data["cards"] if row["name"] in names]
            assert {row["name"] for row in cards} == names, filename
            identities = {row["oracle_id"] for row in cards}
            selected = {**data, "cards": cards, "rulings": [row for row in data.get("rulings", ())
                                                           if row["oracle_id"] in identities]}
            (folder / filename).write_text(json.dumps(selected), encoding="utf-8")
        db = folder / "turn-life-gain-draw.sqlite3"
        build_fixture_database([folder / name for name in sources], db)
        native_fixture.finish_bound_native_database(cls, db, deck_name="Turn life-gain draw", land_count=32)

    def mana(self, game, player, *lands):
        self.priority(game, player)
        for land in lands:
            offers = game.packet("pilot:" + player, full=True)["decision"]["ctx"]["legal"]["actions"]
            offer, = (row for row in offers if row["id"].startswith(f"activate:{land.ref}:"))
            action = game.act("pilot:" + player, {"action_id": offer["id"], "pay": "auto"})
            self.assertTrue(action.ok, action.summary)

    def begin_end_step(self, game, source):
        self.until(game, lambda session: session.state.step == "end_step" and (
            any(item.source_object_id == source.object_id for item in session.state.stack)
            or session.state.pending_decision is not None and session.state.pending_decision.kind == "trigger.order"
        ))

    def test_life_gain_draw_is_a_closed_result_after_an_unconditional_end_step_binding(self):
        from quorune.oracle_ir import compile_oracle_card
        from quorune.resolution_conditions import RESOLUTION_CONDITION_OPERATION

        card = self.db.lookup("Haliya, Guided by Light", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        entry, trigger, warp = ir.faces[0].nodes
        self.assertEqual((1, 2, 3), tuple(node.span.line for node in (entry, trigger, warp)))
        self.assertEqual("step.begin", trigger.event)
        self.assertIsNone(trigger.target_schema)
        self.assertEqual({"all": [{"field": "player", "op": "eq", "value": "$source.controller"},
                                   {"field": "step", "op": "eq", "value": "end_step"}]}, trigger.event_condition)
        self.assertNotIn("intervening_condition", trigger.runtime_coverage)
        effect, = trigger.effects
        self.assertEqual(RESOLUTION_CONDITION_OPERATION, effect["op"])
        self.assertEqual(("controller_life_gained_this_turn", 3), (effect["condition"]["fact"], effect["condition"]["amount"]))
        self.assertEqual([{"op": "draw", "player": "$controller", "count": 1, "private": True}], effect["effects"])
        self.assertIn(RESOLUTION_CONDITION_CAPABILITY, trigger.capability_dependencies)
        for equivalent in ("you have gained", "you gained", "you’ve gained"):
            with self.subTest(equivalent=equivalent):
                alternate = compile_oracle_card(replace(card, oracle_text=card.oracle_text.replace("you've gained", equivalent)), **options)
                self.assertEqual("exact", alternate.status, alternate.material_residuals)
                self.assertEqual(trigger.effects, alternate.faces[0].nodes[1].effects)
        for unsupported in ("you've gained X or more life this turn", "you've gained 3 or more life last turn"):
            with self.subTest(unsupported=unsupported):
                alternate = replace(card, oracle_text=card.oracle_text.replace("you've gained 3 or more life this turn", unsupported))
                self.assertTrue(compile_oracle_card(alternate, **options).material_residuals)
        self.assertEqual("permanent.enter", entry.event)
        self.assertIn("later_turn_exile_cast_permission", warp.runtime_coverage)

    def test_actual_draw_uses_late_gain_after_source_departure_and_ignores_offsetting_loss(self):
        game = self.session(5701)
        source = self.add(game.engine, "Haliya, Guided by Light", ref="late-gain-source")
        heal = self.add(game.engine, "Revitalize", zone="hand", ref="late-gain-response")
        removal = self.add(game.engine, "Unsummon", seat="B", zone="hand", ref="late-gain-removal")
        damage = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref="offsetting-loss")
        plains = tuple(self.add(game.engine, "Generic Bound Plains", ref=f"late-gain-plains-{index}") for index in range(2))
        island = self.add(game.engine, "Island", seat="B", ref="removal-island")
        mountain = self.add(game.engine, "Mountain", seat="B", ref="damage-mountain")
        private = self.add(game.engine, "Generic Bound Plains", zone="library", ref="conditional-private-draw")
        initial_draw = self.add(game.engine, "Generic Bound Plains", zone="library", ref="healing-private-draw")
        for card in (source, heal, removal, damage):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game)
        life = game.state.players["A"].life
        self.begin_end_step(game, source)
        trigger, = game.state.stack
        self.assertEqual(("A", []), (trigger.controller, trigger.targets))
        self.assertEqual(life, game.state.players["A"].life)
        self.assertFalse(game.engine._current_turn_history("player_gained_life"))
        game = self.replay(game, load=True)
        self.mana(game, "B", island)
        self.cast_for(game, "B", removal, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.mana(game, "A", *plains)
        self.cast_for(game, "A", heal)
        self.resolve_top(game)
        self.assertEqual((life + 3, "hand"), (game.state.players["A"].life, game.state.cards[initial_draw.object_id].zone))
        self.mana(game, "B", mountain)
        self.cast_for(game, "B", damage, ["A"])
        self.resolve_top(game)
        self.assertEqual(life, game.state.players["A"].life)
        self.assertEqual([trigger.ref], [item.ref for item in game.state.stack])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[private.object_id].zone)
        self.assertNotIn(private.ref, json.dumps(game.packet("pilot:B", full=True)))
        self.replay(game, load=True)

    def test_actual_prohibited_gain_and_opponents_gain_do_not_satisfy_the_original_draw(self):
        game = self.session(5702)
        source = self.add(game.engine, "Haliya, Guided by Light", ref="prohibited-gain-source")
        prohibition = self.add(game.engine, "Knight of Dusk's Shadow", seat="B", ref="gain-prohibition")
        heals = {seat: self.add(game.engine, "Revitalize", seat=seat, zone="hand", ref=f"gain-{seat}") for seat in "AB"}
        mana = {seat: tuple(self.add(game.engine, "Generic Bound Plains", seat=seat, ref=f"gain-{seat}-{i}") for i in range(2))
                for seat in "AB"}
        for card in (source, prohibition, *heals.values()):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game)
        self.begin_end_step(game, source)
        trigger, = game.state.stack
        life = {seat: game.state.players[seat].life for seat in "AB"}
        for seat in "AB":
            self.mana(game, seat, *mana[seat])
            self.cast_for(game, seat, heals[seat])
            self.resolve_top(game)
        self.assertEqual((life["A"], life["B"] + 3), tuple(game.state.players[seat].life for seat in "AB"))
        self.assertEqual([("B", 3)], [(row.target, row.amount) for row in game.engine._current_turn_history("player_gained_life")])
        self.assertEqual([trigger.ref], [item.ref for item in game.state.stack])
        hand = tuple(game.state.players["A"].zones["hand"])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(hand, tuple(game.state.players["A"].zones["hand"]))
        self.replay(game, load=True)

    def test_actual_entry_union_and_warp_use_replaced_life_gain_for_the_draw(self):
        game = self.session(5703)
        source = self.add(game.engine, "Haliya, Guided by Light", zone="hand", ref="warped-life-source")
        amplifier = self.add(game.engine, "Boon Reflection", ref="entry-gain-double")
        entrant = self.add(game.engine, "Memnite", zone="hand", ref="artifact-creature-entry")
        for card in (source, amplifier, entrant):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"W": 1})
        life = game.state.players["A"].life
        action = self.action(game, "A", source)
        result = game.act("pilot:A", {"action_id": action["id"], "cost_option": "warp", "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("battlefield", life + 2), (game.state.cards[source.object_id].zone, game.state.players["A"].life))
        self.cast_for(game, "A", entrant)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(life + 4, game.state.players["A"].life)
        self.assertEqual([2, 2], [row.amount for row in game.engine._current_turn_history("player_gained_life")])
        self.begin_end_step(game, source)
        self.assertEqual("trigger.order", game.state.pending_decision.kind)
        draw, warp = sorted((item for batch in game.state.pending_trigger_batches for item in batch.items),
                            key=lambda item: item.label.startswith("Warp"))
        self.assertTrue(warp.label.startswith("Warp"))
        result = game.act("pilot:A", {"action_id": "order", "triggers": [draw.ref, warp.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(warp.ref, game.state.stack[-1].ref)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        exiled = game.state.cards[source.object_id]
        self.assertEqual("exile", exiled.zone)
        permission = exiled.annotations["temporary_play_permission"]
        self.assertEqual(("until_used", game.state.turn_sequence + 1),
                         (permission["duration"], permission["not_before_turn_sequence"]))
        self.assertEqual([draw.ref], [item.ref for item in game.state.stack])
        hand = len(game.state.players["A"].zones["hand"])
        self.resolve_top(game)
        self.assertEqual(hand + 1, len(game.state.players["A"].zones["hand"]))
        self.replay(game, load=True)


class ConditionalFirstInstructionTests(InheritedNativeFixture, unittest.TestCase):
    # CR 608.2b–c, 701.25, 702.33, 702.170. Only the first instruction is conditional.
    CARDS = (
        {
            "oracle_id": "a9471b33-b5b0-408a-9900-6964e5fe42da", "name": "Plan the Heist",
            "mana_cost": "{2}{U}{U}", "type_line": "Sorcery",
            "oracle_text": (
                "Surveil 3 if you have no cards in hand. Then draw three cards. (To surveil 3, look at the "
                "top three cards of your library, then put any number of them into your graveyard and the "
                "rest on top of your library in any order.)\n"
                "Plot {3}{U} (You may pay {3}{U} and exile this card from your hand. Cast it as a sorcery "
                "on a later turn without paying its mana cost. Plot only as a sorcery.)"
            ),
            "power": None, "toughness": None, "loyalty": None, "defense": None, "layout": "normal",
            "released_at": "2024-04-19", "colors": ["U"], "color_identity": ["U"],
            "keywords": ["Surveil", "Plot"], "produced_mana": [],
            "legalities": {
                "alchemy": "not_legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
                "duel": "legal", "future": "not_legal", "gladiator": "legal", "historic": "legal",
                "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "not_legal", "paupercommander": "not_legal", "penny": "not_legal", "pioneer": "legal",
                "predh": "not_legal", "premodern": "not_legal", "standard": "legal", "standardbrawl": "legal",
                "timeless": "legal", "tlr": "not_legal", "vintage": "legal",
            },
            "faces": [], "cmc": 4.0,
        },
        {
            "oracle_id": "d6afb1a9-c9ed-4a56-ba7d-700ab71f2e0d", "name": "Fires of Victory",
            "mana_cost": "{1}{R}", "type_line": "Instant",
            "oracle_text": (
                "Kicker {2}{U} (You may pay an additional {2}{U} as you cast this spell.)\n"
                "If this spell was kicked, draw a card. Fires of Victory deals damage to target creature or "
                "planeswalker equal to the number of cards in your hand."
            ),
            "power": None, "toughness": None, "loyalty": None, "defense": None, "layout": "normal",
            "released_at": "2022-09-09", "colors": ["R"], "color_identity": ["R", "U"], "keywords": ["Kicker"],
            "produced_mana": [],
            "legalities": {
                "alchemy": "not_legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
                "duel": "legal", "future": "not_legal", "gladiator": "legal", "historic": "legal",
                "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "not_legal", "paupercommander": "not_legal", "penny": "not_legal", "pioneer": "legal",
                "predh": "not_legal", "premodern": "not_legal", "standard": "not_legal",
                "standardbrawl": "not_legal", "timeless": "legal", "tlr": "legal", "vintage": "legal",
            },
            "faces": [], "cmc": 2.0,
        },
    )
    RULINGS = (
        ("a9471b33-b5b0-408a-9900-6964e5fe42da", (
            ("2024-04-12",
             "Exiling a card using its plot ability is a special action. Once you announce you\u2019re "
             "taking that action, no other player can respond by trying to remove that card from your "
             "hand."),
            ("2024-04-12",
             "If a plotted card has {X} in its mana cost, you must choose 0 as the value of X when "
             "casting it without paying its mana cost."),
            ("2024-04-12",
             "If you\u2019re casting a plotted card from exile without paying its mana cost, you "
             "can\u2019t choose to cast it for any other alternative costs. You can, however, pay "
             "additional costs, such as kicker costs. If the plotted card has any mandatory additional "
             "costs, those must still be paid to cast the spell."),
            ("2024-04-12",
             "Plot abilities are written \u201cPlot [cost],\u201d which means \u201cAny time you have "
             "priority during your main phase while the stack is empty, you may pay [cost] and exile "
             "this card from your hand. It becomes plotted.\u201d"),
            ("2024-04-12",
             "You can\u2019t cast a plotted card on the same turn it became plotted. On any future "
             "turn, you may cast that card from exile without paying its mana cost during your main "
             "phase while the stack is empty."),
            ("2024-04-12",
             "You\u2019ll only surveil 3 if you have no cards in hand when Plan the Heist resolves, "
             "but you\u2019ll still draw three cards either way."),
        )),
        ("d6afb1a9-c9ed-4a56-ba7d-700ab71f2e0d", (
            ("2022-09-09",
             "You will draw a card only if Fires of Victory was kicked, but it will deal damage to the "
             "target creature or planeswalker whether it was kicked or not."),
            ("2024-11-08",
             "If a card or token enters as a copy of a permanent, the new permanent isn't kicked, even "
             "if the original was."),
            ("2024-11-08",
             "If a spell's kicker cost was paid, the spell is \"kicked.\""),
            ("2024-11-08",
             "If you copy a kicked spell on the stack, the copy is also kicked. If the copied spell is "
             "a permanent spell, the token the copy of that spell becomes when it enters is also "
             "kicked."),
            ("2024-11-08",
             "If you put a permanent with a kicker ability onto the battlefield without casting it, "
             "you can't kick it."),
            ("2024-11-08",
             "The kicker ability doesn't let you pay a kicker cost more than once."),
            ("2024-11-08",
             "To determine a spell's total cost, start with the mana cost (or an alternative cost if "
             "another card's effect allows you to pay one instead), add any cost increases (such as "
             "kicker), then apply any cost reductions. The spell's mana value remains unchanged, no "
             "matter what the total cost to cast it was."),
        )),
    )

    @classmethod
    def setUpClass(cls):
        from fixture_db_support import write_fixture_card_subset

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        originals = folder / "conditional-first.json"
        originals.write_text(json.dumps({
            "schema_version": 1,
            "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
            "cards": cls.CARDS,
            "rulings": [
                {"oracle_id": oracle_id, "source": "wotc", "published_at": date, "comment": comment}
                for oracle_id, entries in cls.RULINGS for date, comment in entries
            ],
        }), encoding="utf-8")
        path = folder / "conditional-first.sqlite3"
        build_fixture_database([
            originals,
            write_fixture_card_subset(fixtures, folder, "bound-effect-program-cards.json",
                                      {"Generic Bound Commander", "Generic Bound Plains", "Generic Bound Body", "Unsummon"}),
            write_fixture_card_subset(fixtures, folder, "public-history-query-cards.json", {"Island"}),
            write_fixture_card_subset(fixtures, folder, "all-player-turn-rule-cards.json", {"Twincast", "Mountain"}),
            write_fixture_card_subset(fixtures, folder, "public-condition-self-replacement-cards.json",
                                      {"Generic Public Replacement Chandra"}),
        ], path)
        native_fixture.finish_bound_native_database(cls, path, deck_name="Conditional first instructions")

    def test_separate_spans_and_bound_results_preserve_plot_and_kicker(self):
        from quorune.oracle_ir import compile_oracle_card
        from quorune.query_effect_amount_model import PublicQueryAmountSpec
        from test_controller_creature_keyword_absence import register_card

        for name, keyword, price, child, tail in (
            ("Plan the Heist", "plot", "{3}{U}", "surveil", "draw"),
            ("Fires of Victory", "kicker", "{2}{U}", "draw", "damage"),
        ):
            with self.subTest(name=name):
                card = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                nodes = ir.faces[0].nodes
                self.assertEqual(3, len(nodes))
                for node in nodes:
                    self.assertEqual(node.text, card.oracle_text[node.span.start:node.span.end])
                special, = (node for node in nodes if node.kind == "keyword_ability")
                first, second = (node for node in nodes if node.kind == "spell_ability")
                self.assertEqual(first.span.line, second.span.line)
                self.assertEqual(card.oracle_text.splitlines()[first.span.line - 1], first.text + " " + second.text)
                self.assertEqual(price, special.handlers[0]["lifecycle" if keyword == "plot" else "kicker"]["cost_text"])
                self.assertIn(RESOLUTION_CONDITION_CAPABILITY, first.capability_dependencies)
                self.assertIsNone(first.target_schema)
                binding, semantics = register_card(self.db, self.registry, name)
                self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
                self.assertEqual("capability_closed", binding["trust_basis"])
                program, = (p for p in semantics.programs_for_oracle(card.oracle_id) if p.event == "resolve")
                guard, unconditional = program.effects
                self.assertEqual("apply_if_public_condition", guard["op"])
                self.assertEqual([child], [effect["op"] for effect in guard["effects"]])
                self.assertEqual(tail, unconditional["op"])
                self.assertEqual(second.target_schema, program.target_schema)
                if keyword == "plot":
                    self.assertEqual(("controller_hand_count_at_most", 0),
                                     (guard["condition"]["kind"], guard["condition"]["amount"]))
                    self.assertEqual((3, 3), (guard["effects"][0]["count"], unconditional["count"]))
                    self.assertIsNone(program.target_schema)
                else:
                    self.assertEqual("$context.kicked", guard["cast_fact"])
                    self.assertEqual(1, guard["effects"][0]["count"])
                    self.assertEqual(["creature", "planeswalker"], program.target_schema["types_any"])
                    self.assertEqual(1, program.target_schema["count"])
                    self.assertIn("quantity_expression.public_query_effect_amount", second.capability_dependencies)
                    amount = PublicQueryAmountSpec.from_dict(unconditional["amount"])
                    self.assertEqual(("hand",), amount.quantity.query.zones)

    def test_unsupported_conditions_or_followups_keep_the_full_card_unresolved(self):
        from quorune.oracle_ir import compile_oracle_card

        for name, changes in (
            ("Plan the Heist", (("no cards in hand", "no creature cards in hand"),
                                ("Then draw three cards.", "Then draw three cards if you do."),
                                ("Then draw three cards.", "Then draw three cards. Rewrite the game."))),
            ("Fires of Victory", (("If this spell was kicked", "If this spell was kicked twice"),
                                  ("Fires of Victory deals", "Another source deals"),
                                  ("cards in your hand.", "cards in your hand this way."))),
        ):
            record = self.db.lookup(name, fuzzy=False)
            for old, new in changes:
                with self.subTest(name=name, changed=new):
                    altered = replace(record, oracle_text=record.oracle_text.replace(old, new, 1))
                    ir = compile_oracle_card(altered, capability_registry=self.registry,
                                             capability_profile="commander_review")
                    self.assertNotEqual("exact", ir.status)
                    self.assertTrue(ir.material_residuals)

    def clear_hand(self, game, seat="A"):
        for card_id in tuple(game.state.players[seat].zones["hand"]):
            game.engine.move_card(card_id, "library", log=False)

    def lands(self, game, seat, *names):
        return [self.add(game.engine, name, seat=seat, ref=f"land-{seat}-{i}") for i, name in enumerate(names)]

    def reloaded(self, game):
        expected = authoritative_state_hash(game.state)
        resumed = self.replay(game, load=True)
        self.assertEqual(expected, authoritative_state_hash(resumed.state))
        return resumed

    def assert_private(self, game, actor, card_ids):
        for viewer in (*("pilot:" + seat for seat in "ABCD" if seat != actor), "spectator"):
            packet = json.dumps(game.packet(viewer, full=True))
            for card_id in card_ids:
                self.assertNotIn(game.state.cards[card_id].ref, packet)

    def test_surveil_checks_the_hand_at_resolution_and_only_then_draws_three(self):
        for index, mode in enumerate(("nonempty", "empty", "last card in response")):
            with self.subTest(mode=mode):
                game = self.session(608204100 + index)
                self.clear_hand(game)
                spell = self.add(game.engine, "Plan the Heist", zone="hand")
                if mode != "empty":
                    response = self.add(game.engine, "Unsummon", zone="hand")
                target = self.add(game.engine, "Generic Bound Body", seat="B")
                self.lands(game, "A", *("Island",) * 5)
                scenario.prepare_checkpoint(self, game, spell)
                self.cast(game, "A", spell)
                if mode == "last card in response":
                    self.cast(game, "A", response, [target.ref])
                    self.resolve_top(game)
                hand = set(game.state.players["A"].zones["hand"])
                top = list(reversed(game.state.players["A"].zones["library"][-4:]))
                pending = self.resolve(game)
                if mode == "nonempty":
                    self.assertIsNone(pending)
                    draws = top[:3]
                else:
                    self.assertFalse(hand)
                    self.assertEqual("semantic.choice", pending.kind)
                    refs = [game.state.cards[card_id].ref for card_id in top]
                    schema = pending.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]
                    self.assertEqual(refs[:3], schema["legal_refs"])
                    self.assert_private(game, "A", top[:3])
                    command = {"action_id": "choose", "cards": {"top": [refs[2], refs[0]], "graveyard": [refs[1]]}}
                    assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
                    assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {
                        "action_id": "choose", "cards": {"top": refs[:2], "graveyard": [refs[3]]},
                    })
                    game = self.reloaded(game)
                    scenario.accepted_action(self, game.act, "pilot:A", command)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("graveyard", game.state.cards[top[1]].zone)
                    draws = [top[2], top[0], top[3]]
                self.assertEqual(hand | set(draws), set(game.state.players["A"].zones["hand"]))
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.assert_private(self.reloaded(game), "A", draws)

    def test_plot_is_a_special_action_with_a_later_free_main_phase_cast(self):
        game = self.session(608204110)
        for seat in "ABCD":
            self.clear_hand(game, seat)
        spell = self.add(game.engine, "Plan the Heist", zone="hand")
        lands = self.lands(game, "A", "Island", "Mountain", "Mountain", "Mountain")
        scenario.prepare_checkpoint(self, game, spell)

        def offers():
            rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            return [row for row in rows if row.get("card") == game.state.cards[spell.object_id].ref]

        stage, = [row for row in offers() if row.get("action") == "stage_cast_lifecycle"]
        command = {"action_id": stage["id"], "pay": "auto"}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertFalse(game.state.stack)
        self.assertTrue(all(game.state.cards[c.object_id].tapped for c in lands))
        plotted = game.state.cards[spell.object_id]
        self.assertEqual("exile", plotted.zone)
        self.assertFalse(plotted.face_down)
        self.priority(game, "A")
        self.assertFalse(offers())
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {
            "action_id": "cast:" + plotted.ref, "cost_option": "plot", "pay": "auto",
        })
        game = self.reloaded(game)
        for seat in "BCDA":
            self.until(game, lambda s: s.state.active_player == seat and s.state.phase == "precombat_main")
            self.priority(game, "A")
            if seat != "A":
                self.assertFalse(offers())
        cast, = [row for row in offers() if row.get("action") == "cast"]
        option, = cast["cost_options"]
        self.assertEqual("plot", option["id"])
        self.assertEqual(0, sum(option["requirements"].values()))
        hand = len(game.state.players["A"].zones["hand"])
        self.assertGreater(hand, 0)
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": cast["id"], "cost_option": "plot", "pay": "auto",
        })
        self.assertEqual("stack", game.state.cards[spell.object_id].zone)
        self.assertFalse(any(game.state.cards[c.object_id].tapped for c in lands))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(hand + 3, len(game.state.players["A"].zones["hand"]))
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.reloaded(game)

    def cast_hand_damage(self, game, spell, target, *, kicked):
        self.priority(game, "A")
        action = self.action(game, "A", spell)
        options = {option["id"]: option for option in action["cost_options"]}
        self.assertEqual({"normal", "kicked"}, set(options))
        for mode, expected in (("normal", {"R": 1, "GENERIC": 1}), ("kicked", {"R": 1, "U": 1, "GENERIC": 3})):
            self.assertEqual(expected, {k: v for k, v in options[mode]["requirements"].items() if v})
        command = {"action_id": action["id"], "cost_option": "kicked" if kicked else "normal",
                   "targets": [target.ref], "pay": "auto"}
        for targets in ([], ["B"], [target.ref, target.ref]):
            assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, "targets": targets})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        cast, = game.state.stack
        self.assertIs(kicked, cast.context["kicked"])
        self.assertEqual([target.ref], cast.targets)
        return cast.ref

    def test_damage_uses_the_current_hand_after_the_conditional_draw(self):
        cases = (
            (False, False, False, 0), (False, False, False, 1), (False, False, True, 1),
            (True, False, False, 1), (True, True, False, 1),
        )
        for index, (kicked, walker, respond, held) in enumerate(cases):
            with self.subTest(kicked=kicked, walker=walker, respond=respond, held=held):
                game = self.session(608204120 + index)
                self.clear_hand(game)
                spell = self.add(game.engine, "Fires of Victory", zone="hand")
                if held:
                    self.add(game.engine, "Island", zone="hand", ref="held-card")
                if respond:
                    answer = self.add(game.engine, "Unsummon", zone="hand")
                    other = self.add(game.engine, "Generic Bound Body", seat="C", ref="returned-body")
                target = self.add(game.engine, "Generic Public Replacement Chandra" if walker else "Generic Bound Body",
                                  seat="B", ref="damage-recipient")
                if walker:
                    target.counters["loyalty"] = 4
                lands = self.lands(game, "A", "Mountain", "Island", "Island", "Island", "Island")
                scenario.prepare_checkpoint(self, game, spell)
                self.cast_hand_damage(game, spell, target, kicked=kicked)
                self.assertEqual(5 if kicked else 2, sum(game.state.cards[c.object_id].tapped for c in lands))
                if respond:
                    self.cast(game, "A", answer, [other.ref])
                    self.resolve_top(game)
                hand = set(game.state.players["A"].zones["hand"])
                self.assertEqual(held, len(hand))
                game = self.reloaded(game)
                self.assertIsNone(self.resolve(game))
                drawn = set(game.state.players["A"].zones["hand"]) - hand
                self.assertEqual(int(kicked), len(drawn))
                current = game.state.cards[target.object_id]
                self.assertEqual(held + int(kicked),
                                 4 - current.counters["loyalty"] if walker else current.marked_damage)
                self.assert_private(self.reloaded(game), "A", drawn)

    def test_departed_sole_target_suppresses_even_the_paid_draw(self):
        game = self.session(608204130)
        spell = self.add(game.engine, "Fires of Victory", zone="hand")
        target = self.add(game.engine, "Generic Bound Body", seat="B")
        response = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        lands = self.lands(game, "A", "Mountain", "Island", "Island", "Island", "Island")
        self.lands(game, "B", "Island")
        scenario.prepare_checkpoint(self, game, spell, response)
        self.cast_hand_damage(game, spell, target, kicked=True)
        hand = set(game.state.players["A"].zones["hand"])
        self.cast(game, "B", response, [target.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[target.object_id].zone)
        game = self.reloaded(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(hand, set(game.state.players["A"].zones["hand"]))
        self.assertTrue(all(game.state.cards[c.object_id].tapped for c in lands))
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.reloaded(game)

    def test_copy_keeps_kicker_but_reads_its_own_controller_hand_and_target(self):
        game = self.session(608204140)
        for seat, count in (("A", 1), ("B", 3)):
            self.clear_hand(game, seat)
            for i in range(count):
                self.add(game.engine, "Island", seat=seat, zone="hand", ref=f"held-{seat}-{i}")
        spell = self.add(game.engine, "Fires of Victory", zone="hand")
        copy_spell = self.add(game.engine, "Twincast", seat="B", zone="hand")
        first = self.add(game.engine, "Generic Bound Body", seat="C", ref="original-target")
        second = self.add(game.engine, "Generic Bound Body", seat="D", ref="copy-target")
        self.lands(game, "A", "Mountain", "Island", "Island", "Island", "Island")
        self.lands(game, "B", "Island", "Island")
        scenario.prepare_checkpoint(self, game, spell, copy_spell)
        original = self.cast_hand_damage(game, spell, first, kicked=True)
        self.cast(game, "B", copy_spell, [original])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        command = {"action_id": "choose", "targets": [second.ref]}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
        scenario.accepted_action(self, game.act, "pilot:B", command)
        copied, = (item for item in game.state.stack if item.kind == "spell_copy")
        self.assertIs(True, copied.context["kicked"])
        self.assertEqual(("B", [second.ref]), (copied.controller, copied.targets))
        hands = {seat: set(game.state.players[seat].zones["hand"]) for seat in "AB"}
        game = self.reloaded(game)
        self.resolve_top(game)
        self.assertEqual(4, game.state.cards[second.object_id].marked_damage)
        self.assertEqual(0, game.state.cards[first.object_id].marked_damage)
        self.assertEqual(hands["A"], set(game.state.players["A"].zones["hand"]))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, game.state.cards[first.object_id].marked_damage)
        for seat, hand in hands.items():
            drawn = set(game.state.players[seat].zones["hand"]) - hand
            self.assertEqual(1, len(drawn))
            self.assert_private(game, seat, drawn)
        self.reloaded(game)


class EntryUntapSubtypeCounterTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="entry-untap.sqlite3",
        sources=("entry-untap-subtype-counter-cards.json",),
        deck_name="Entry untap",
    )

    def start(self, seed, *, target_name="Grizzly Bears", tapped=True, stun=False, response=None):
        game = self.session(seed)
        bear = self.add(game.engine, "Little Bear", zone="hand")
        foreign = self.add(game.engine, "Grizzly Bears", seat="D", ref="foreign-bear")
        artifact = self.add(game.engine, "Sol Ring", ref="noncreature")
        target = self.add(game.engine, target_name, ref="chosen-creature") if target_name else None
        if target is not None:
            target.tapped = tapped
            if stun:
                target.counters["stun"] = 1
        reply = None
        if response == "Amoeboid Changeling":
            reply = self.add(game.engine, response, seat="B")
            reply.acquired_control_turn_count = -1
        elif response is not None:
            reply_seat = "A" if response == "Cloudshift" else "B"
            reply = self.add(game.engine, response, seat=reply_seat, zone="hand")
        if response == "Imprisoned in the Moon":
            orrery = self.add(game.engine, "Vedalken Orrery", seat="B")
            self.assert_closed(game, orrery)
        self.assert_closed(game, bear)
        if reply is not None:
            self.assert_closed(game, reply)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, actor="A", active="B", mana={"C": 2, "G": 1, "W": 1})
        game.state.players["B"].mana_pool.update({"C": 3, "U": 1, "R": 2})
        self.checkpoint(game)
        self.cast_for(game, "A", bear, reserve={"W": 1})
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[bear.object_id].zone)
        if target is not None:
            decision = game.state.pending_decision
            self.assertEqual("semantic.target", decision.kind)
            schema = decision.payload_by_actor["A"]["target_schema"]
            self.assertEqual([target.ref], schema["groups"][0]["legal_refs"])
            prior = authoritative_state_hash(game.state)
            for rejected in (bear, foreign, artifact):
                result = game.act("pilot:A", {"action_id": "choose", "targets": [rejected.ref]})
                self.assertFalse(result.ok, result.summary)
                self.assertEqual(prior, authoritative_state_hash(game.state))
            self.target(game, "A", [target.ref])
        return game, bear, target, reply

    def test_legal_targets_and_ordered_counter_even_when_untap_does_not_change_state(self):
        cases = (
            ("Grizzly Bears", True, False, False, 1, ("permanent.untap", "counter.add")),
            ("Grizzly Bears", False, False, False, 1, ("counter.add",)),
            ("Grizzly Bears", True, True, True, 1, ("permanent.untap.replaced", "counter.add")),
            ("Hill Giant", True, False, False, 0, ("permanent.untap",)),
        )
        for offset, (name, tapped, stun, final_tapped, counters, sequence) in enumerate(cases):
            with self.subTest(name=name, tapped=tapped, stun=stun):
                game, _, target, _ = self.start(950000 + offset, target_name=name, tapped=tapped, stun=stun)
                if offset == 1:
                    game = self.replay(game, load=True)
                cutoff = game.state.event_sequence
                self.resolve_top(game)
                current = game.state.cards[target.object_id]
                self.assertEqual(final_tapped, current.tapped)
                self.assertEqual(0, current.counters.get("stun", 0))
                self.assertEqual(counters, current.counters.get("+1/+1", 0))
                events = tuple(event.code for event in game.state.events if event.event_id > cutoff
                               and event.code in {"permanent.untap", "permanent.untap.replaced", "counter.add"})
                self.assertEqual(sequence, events)
                if offset in (1, 2):
                    self.replay(game, load=True)

        game, source, _, _ = self.start(950004, target_name=None)
        self.assertFalse(self.trigger_count(game, source))
        self.assertEqual("priority", game.state.pending_decision.kind)

    def test_uses_the_current_subtype_and_survives_source_departure(self):
        for offset, (gains_type, name) in enumerate(((True, "Hill Giant"), (False, "Grizzly Bears"))):
            with self.subTest(gains_type=gains_type):
                game, _, target, changer = self.start(950010 + offset, target_name=name, response="Amoeboid Changeling")
                self.priority(game, "B")
                wording = "gains all creature types" if gains_type else "loses all creature types"
                ability, = (item for item in game.engine._activated_abilities(changer) if wording in item.effect_text.casefold())
                result = game.act("pilot:B", {"action_id": f"activate:{changer.ref}:{ability.ability_id}",
                                             "targets": [target.ref], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.resolve_top(game)
                self.resolve_top(game)
                current = game.state.cards[target.object_id]
                self.assertFalse(current.tapped)
                self.assertEqual(int(gains_type), current.counters.get("+1/+1", 0))
                if gains_type:
                    self.replay(game, load=True)

        game, source, target, response = self.start(950012, response="Unsummon")
        self.cast_for(game, "B", response, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.resolve_top(game)
        current = game.state.cards[target.object_id]
        self.assertFalse(current.tapped)
        self.assertEqual(1, current.counters.get("+1/+1", 0))
        self.replay(game, load=True)

    def test_illegal_target_suppresses_both_instructions_and_cannot_follow_reentry(self):
        responses = (("B", "Act of Aggression"), ("A", "Cloudshift"), ("B", "Imprisoned in the Moon"))
        for offset, (seat, response) in enumerate(responses):
            with self.subTest(response=response):
                game, source, target, reply = self.start(950020 + offset, response=response)
                original = target.logical_object_id
                if response == "Act of Aggression":
                    self.priority(game, seat)
                    offered = self.action(game, seat, reply)
                    mana_only, = (option for option in offered["cost_options"] if not option.get("additional_life"))
                    result = game.act(f"pilot:{seat}", {"action_id": offered["id"], "cost_option": mana_only["id"],
                                                       "targets": [target.ref], "pay": "auto"})
                    self.assertTrue(result.ok, result.summary)
                else:
                    self.cast_for(game, seat, reply, [target.ref])
                self.resolve_top(game)
                current = game.state.cards[target.object_id]
                if response == "Cloudshift":
                    self.assertNotEqual(original, current.logical_object_id)
                elif response == "Act of Aggression":
                    self.assertEqual("B", current.controller)
                else:
                    self.assertNotIn("creature", game.engine._effective_type_parts(current)[0])
                if response == "Cloudshift":
                    game = self.replay(game, load=True)
                cutoff = game.state.event_sequence
                self.resolve_top(game)
                current = game.state.cards[target.object_id]
                self.assertFalse(self.trigger_count(game, source))
                self.assertEqual(0, current.counters.get("+1/+1", 0))
                self.assertFalse(any(event.event_id > cutoff and event.code in {"permanent.untap", "counter.add"}
                                     for event in game.state.events))
                if response == "Cloudshift":
                    self.replay(game, load=True)

    def test_generated_branch_rejects_malformed_shape_and_wrong_trigger(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import compile_oracle_card
        from quorune.replacement.immutable import thaw_value
        from quorune.rules.conditional_artifact_results import BRANCH_CAPABILITY

        record = self.db.lookup("Little Bear", fuzzy=False)
        def compile_record(card):
            return compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")

        ir = compile_record(record)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = (node for node in ir.faces[0].nodes if node.kind == "triggered_ability")
        self.assertEqual("self-entry-untap-subtype-counter-v1", node.template_id)
        self.assertIn(BRANCH_CAPABILITY, node.capability_dependencies)
        for old, new in (
            ("is a Bear", "is a Spork"), ("on it", "on another target creature"),
            ("you control", "an opponent controls"), ("a +1/+1", "two +1/+1"),
        ):
            with self.subTest(text=new):
                changed = replace(record, oracle_text=record.oracle_text.replace(old, new))
                self.assertTrue(compile_record(changed).material_residuals)

        game = self.session(950030)
        source = self.add(game.engine, "Little Bear", zone="hand")
        program, = (item for item in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if item.event == "permanent.enter.self")
        forged = thaw_value(program.effects)
        forged[1]["effects"][0]["card"] = "$target.1"
        remaining = tuple(cap for cap in program.capability_dependencies if cap != BRANCH_CAPABILITY)
        for changed in (
            replace(program, effects=tuple(forged)), replace(program, event="creature.dies.self"),
            replace(program, capability_dependencies=remaining,
                    capability_closure=self.registry.closure(remaining, profile="commander_review").to_dict()),
        ):
            self.assertFalse(bind_semantic_program_runtime(
                changed, capability_registry=self.registry, profile="commander_review",
            )["strict"])


    def test_omitting_the_subtype_test_mutation_is_killed(self):
        def witness():
            game, _, target, _ = self.start(950040, target_name="Hill Giant")
            self.resolve_top(game)
            current = game.state.cards[target.object_id]
            self.assertFalse(current.tapped)
            self.assertEqual(0, current.counters.get("+1/+1", 0))

        witness()
        with patch("quorune.rules.conditional_artifact_results.object_matches_query", return_value=True):
            with self.assertRaisesRegex(AssertionError, r"^0 != 1$"):
                witness()


_LIFE_UNLESS_FORMATS = {
    "alchemy": "not_legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
    "duel": "legal", "future": "not_legal", "gladiator": "legal", "historic": "legal", "legacy": "legal",
    "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal", "pauper": "not_legal",
    "paupercommander": "not_legal", "penny": "legal", "pioneer": "legal", "predh": "not_legal",
    "premodern": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal", "timeless": "legal",
    "tlr": "not_legal", "vintage": "legal",
}
_LIFE_UNLESS_FIXTURE = {
    "schema_version": 1,
    "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
    "cards": [
        {
            "oracle_id": "6dd887be-484b-4ecc-8c02-8cce7e43ec89", "name": "Reaver Drone",
            "mana_cost": "{B}", "cmc": 1.0, "type_line": "Creature — Eldrazi Drone",
            "oracle_text": "Devoid (This card has no color.)\nAt the beginning of your upkeep, "
                           "you lose 1 life unless you control another colorless creature.",
            "power": "2", "toughness": "1", "loyalty": None, "defense": None, "layout": "normal",
            "released_at": "2016-01-22", "colors": [], "color_identity": ["B"], "keywords": ["Devoid"],
            "produced_mana": [], "faces": [],
            "legalities": {
                **_LIFE_UNLESS_FORMATS, "brawl": "not_legal", "competitivebrawl": "not_legal",
                "gladiator": "not_legal", "historic": "not_legal", "penny": "not_legal",
                "timeless": "not_legal", "tlr": "legal",
            },
        },
        {
            "oracle_id": "cffcd887-660c-4646-9333-bcc8549f6609", "name": "Fathom Fleet Boarder",
            "mana_cost": "{2}{B}", "cmc": 3.0, "type_line": "Creature — Orc Pirate",
            "oracle_text": "When this creature enters, you lose 2 life "
                           "unless you control another Pirate.",
            "power": "3", "toughness": "3", "loyalty": None, "defense": None, "layout": "normal",
            "released_at": "2018-01-19", "colors": ["B"], "color_identity": ["B"], "keywords": [],
            "produced_mana": [], "faces": [],
            "legalities": {
                **_LIFE_UNLESS_FORMATS, "pauper": "legal", "paupercommander": "legal", "tlr": "legal",
            },
        },
        {
            "oracle_id": "e1e5ad8c-d425-44ad-a8f6-e9290667f6f5", "name": "Bellowing Saddlebrute",
            "mana_cost": "{3}{B}", "cmc": 4.0, "type_line": "Creature — Orc Warrior",
            "oracle_text": "Raid — When this creature enters, you lose "
                           "4 life unless you attacked this turn.",
            "power": "4", "toughness": "5", "loyalty": None, "defense": None, "layout": "normal",
            "released_at": "2014-09-26", "colors": ["B"], "color_identity": ["B"], "keywords": ["Raid"],
            "produced_mana": [], "faces": [], "legalities": _LIFE_UNLESS_FORMATS,
        },
    ],
    "rulings": [
        {
            "oracle_id": "6dd887be-484b-4ecc-8c02-8cce7e43ec89", "published_at": "2016-01-22", "source": "wotc",
            "comment": "Whether you control another colorless creature is checked as the ability resolves. "
                       "This check will happen even if Reaver Drone leaves the battlefield in response to the "
                       "ability.",
        },
        {
            "oracle_id": "cffcd887-660c-4646-9333-bcc8549f6609", "published_at": "2018-01-19", "source": "wotc",
            "comment": "Fathom Fleet Boarder’s ability triggers regardless of whether you control another "
                       "Pirate. Whether you control another Pirate is checked only as the ability resolves.",
        },
        {
            "oracle_id": "e1e5ad8c-d425-44ad-a8f6-e9290667f6f5", "published_at": "2024-11-08", "source": "wotc",
            "comment": "Raid abilities care only that you attacked with a creature. It doesn't matter how "
                       "many creatures you attacked with or which player, planeswalker, or battle those "
                       "creatures attacked.",
        },
        {
            "oracle_id": "e1e5ad8c-d425-44ad-a8f6-e9290667f6f5", "published_at": "2024-11-08", "source": "wotc",
            "comment": "Raid abilities evaluate the entire turn to see if you attacked with a creature. That "
                       "creature doesn't have to still be on the battlefield. Similarly, the player, "
                       "planeswalker, or battle it attacked doesn't have to still be in the game or on the "
                       "battlefield.",
        },
    ],
}


class AttackHistoryLifeLossTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fixture_db_support import write_fixture_card_subset

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        source = folder / "life-unless.json"
        source.write_text(json.dumps(_LIFE_UNLESS_FIXTURE), encoding="utf-8")
        support = [
            write_fixture_card_subset(fixtures, folder, filename + "-cards.json", names)
            for filename, names in (
                ("attack-history-draw-discard", {"Chart a Course"}),
                ("activated-self-transform", {"Word of Seizing", "Mountain", "Swamp"}),
                ("activation-paid-result-slot", {"Vedalken Orrery", "Island", "Boomerang"}),
                ("declared-attacker-controller-life", {"Jace Beleren", "Invasion of Zendikar // Awakened Skyclave"}),
            )
        ]
        path = folder / "attack-history.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", source, *support], path)
        native_fixture.finish_bound_native_database(cls, path, deck_name="Attacks this turn")

    def test_unconditional_entry_and_draw_share_only_the_resolving_controllers_history(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import compile_oracle_card
        from quorune.public_history_query_model import PUBLIC_HISTORY_QUERY_CAPABILITY
        from quorune.resolution_conditions import RESOLUTION_CONDITION_OPERATION
        from test_controller_creature_keyword_absence import register_card

        conditions = []
        for name in ("Bellowing Saddlebrute", "Chart a Course"):
            with self.subTest(name=name):
                record = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(
                    record, capability_registry=self.registry, capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                node, = ir.faces[0].nodes
                self.assertEqual(record.oracle_text, record.oracle_text[node.span.start:node.span.end])
                self.assertIsNone(node.target_schema)
                binding, semantics = register_card(self.db, self.registry, name)
                self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
                self.assertEqual("capability_closed", binding["trust_basis"])
                program, = semantics.programs_for_oracle(record.oracle_id)
                if name == "Bellowing Saddlebrute":
                    self.assertEqual("permanent.enter.self", program.event)
                    self.assertNotIn("intervening_condition", node.runtime_coverage)
                    wrapper, = program.effects
                    loss, = wrapper["effects"]
                    self.assertEqual(("lose_life", "$controller", 4), (loss["op"], loss["player"], loss["amount"]))
                else:
                    draw, wrapper = program.effects
                    self.assertEqual(("draw", "$controller", 2), (draw["op"], draw["player"], draw["count"]))
                    discard, = wrapper["effects"]
                    self.assertEqual(("choose_cards_apnap", ["$controller"], 1, True),
                                     (discard["op"], discard["players"], discard["count"], discard["hidden"]))
                self.assertEqual((RESOLUTION_CONDITION_OPERATION, "$controller"), (wrapper["op"], wrapper["player"]))
                condition = wrapper["condition"]
                self.assertEqual(("history_count_at_most", 0), (condition["kind"], condition["amount"]))
                query = condition["history_query"]
                self.assertEqual(("controller", "creature_attacked"), (query["relation"], query["event"]))
                conditions.append(condition)
                for dependency in (RESOLUTION_CONDITION_CAPABILITY, PUBLIC_HISTORY_QUERY_CAPABILITY):
                    self.assertIn(dependency, program.capability_dependencies)
                    deps = tuple(d for d in program.capability_dependencies if d != dependency)
                    closure = self.registry.closure(deps, profile="commander_review").to_dict()
                    missing = replace(program, capability_dependencies=deps, capability_closure=closure)
                    denied = bind_semantic_program_runtime(
                        missing, capability_registry=self.registry, profile="commander_review",
                    )
                    self.assertFalse(denied["strict"], denied)
                    self.assertIn("capability:undeclared_runtime_dependency:" + dependency, denied["blockers"])
        self.assertEqual(conditions[0], conditions[1])

    def test_source_exclusion_and_unrelated_history_stay_outside_the_condition(self):
        from quorune.oracle_ir import compile_oracle_card

        record = self.db.lookup("Bellowing Saddlebrute")
        variants = [
            replace(record, oracle_text=record.oracle_text.replace("you attacked this turn", condition))
            for condition in ("an opponent attacked this turn", "you attacked last turn",
                              "you attacked with a Warrior this turn", "you control another Villain",
                              "you control a BogusType", "you control a colorless creature")
        ]
        for card in (self.db.lookup("Reaver Drone"), self.db.lookup("Fathom Fleet Boarder"), *variants):
            with self.subTest(text=card.oracle_text):
                ir = compile_oracle_card(
                    card, capability_registry=self.registry, capability_profile="commander_review",
                )
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(any(r.kind == "trigger_effect" and "unless" in r.text for r in ir.material_residuals))

    def _lands(self, game, seat, name, count):
        for i in range(count):
            self.add(game.engine, name, seat=seat, ref=f"mana-{seat}-{name}-{i}")

    def _reload(self, game):
        loaded = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(loaded.state))
        return loaded

    def _enter(self, game, source):
        life = game.state.players["A"].life
        self.cast_for(game, "A", source)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertEqual(life, game.state.players["A"].life)
        return self._reload(game)

    def test_opponents_attack_and_later_control_of_the_source_do_not_change_the_trigger(self):
        game = self.session(603119001)
        source = self.add(game.engine, "Bellowing Saddlebrute", zone="hand")
        flash = self.add(game.engine, "Vedalken Orrery")
        attacker = self.add(game.engine, "Grizzly Bears", seat="B")
        attacker.acquired_control_turn_count = -1
        take = self.add(game.engine, "Word of Seizing", seat="B", zone="hand")
        self._lands(game, "A", "Swamp", 4)
        self._lands(game, "B", "Mountain", 5)
        scenario.prepare_checkpoint(self, game, source, flash, take, actor="B", active="B")
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.attackers")
        scenario.accepted_action(self, game.act, "pilot:B", {
            "action_id": "attack", "attackers": {attacker.ref: "C"},
        })
        self.assertEqual(["B"], [event.actor for event in game.engine._current_turn_history("creature_attacked")])
        game = self._enter(game, source)
        self.cast_for(game, "B", take, [game.state.cards[source.object_id].ref])
        self.resolve_top(game)
        game = self._reload(game)
        self.assertEqual("B", game.state.cards[source.object_id].controller)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.assertEqual((36, 40), (game.state.players["A"].life, game.state.players["B"].life))
        self._reload(game)

    def test_original_trigger_survives_departure_and_a_second_entry_has_its_own_trigger(self):
        game = self.session(603119002)
        source = self.add(game.engine, "Bellowing Saddlebrute", zone="hand")
        flash = self.add(game.engine, "Vedalken Orrery")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self._lands(game, "A", "Swamp", 8)
        self._lands(game, "B", "Island", 1)
        scenario.prepare_checkpoint(self, game, source, flash, bounce)
        game = self._enter(game, source)
        self.priority(game, "B")
        action = self.action(game, "B", game.state.cards[bounce.object_id])
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", {
            "action_id": action["id"], "targets": ["mana-A-Swamp-0"], "pay": "auto",
        })
        original = game.state.cards[source.object_id]
        first = original.logical_object_id
        trigger = game.state.stack[-1].ref
        self.cast_for(game, "B", bounce, [original.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.cast_for(game, "A", game.state.cards[source.object_id])
        self.resolve_top(game)
        game = self._reload(game)
        self.assertNotEqual(first, game.state.cards[source.object_id].logical_object_id)
        self.assertEqual(2, self.trigger_count(game, source))
        self.assertNotEqual(trigger, game.state.stack[-1].ref)
        self.resolve_top(game)
        self.assertEqual(36, game.state.players["A"].life)
        self.assertEqual(trigger, game.state.stack[-1].ref)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(32, game.state.players["A"].life)
        self._reload(game)

    def test_committed_attacks_survive_lost_attackers_and_defenders_for_both_results(self):
        for index, destination in enumerate(("player", "planeswalker", "battle", "multiple")):
            with self.subTest(destination=destination):
                game = self.session(603119010 + index)
                source = self.add(game.engine, "Bellowing Saddlebrute", zone="hand")
                chart = self.add(game.engine, "Chart a Course", zone="hand")
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                attacker = self.add(game.engine, "Grizzly Bears", ref="first-attacker")
                attacker.acquired_control_turn_count = -1
                defender = None
                if destination == "battle":
                    defender = self.add(game.engine, "Invasion of Zendikar", seat="C")
                    defender.counters["defense"], defender.battle_protector = 3, "B"
                elif destination == "planeswalker":
                    defender = self.add(game.engine, "Jace Beleren", seat="B")
                    defender.counters["loyalty"] = 3
                if defender is not None:
                    remove = self.add(game.engine, "Boomerang", seat="B", zone="hand")
                assignments = [(attacker, defender.ref if defender else "B")]
                if destination == "multiple":
                    other = self.add(game.engine, "Grizzly Bears", ref="second-attacker")
                    other.acquired_control_turn_count = -1
                    assignments.append((other, "C"))
                self._lands(game, "A", "Swamp", 4)
                self._lands(game, "A", "Island", 5)
                self._lands(game, "B", "Island", 3)
                cards = [self.add(game.engine, "Island", zone="library", ref=f"hidden-{i}") for i in range(2)]
                scenario.prepare_checkpoint(self, game, source, chart, bounce)
                self.attack(game, assignments)
                self.cast_for(game, "B", bounce, [attacker.ref])
                self.resolve_top(game)
                self.assertEqual("hand", game.state.cards[attacker.object_id].zone)
                if defender is not None:
                    self.cast_for(game, "B", remove, [defender.ref])
                    self.resolve_top(game)
                    self.assertEqual("hand", game.state.cards[defender.object_id].zone)
                self.until(game, lambda s: s.state.phase == "postcombat_main")
                history = game.engine._current_turn_history("creature_attacked")
                self.assertEqual(["A"] * len(assignments), [event.actor for event in history])
                game = self._enter(game, source)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(40, game.state.players["A"].life)
                self.cast_for(game, "A", chart)
                self.assertIsNone(self.resolve(game))
                game = self._reload(game)
                for card in cards:
                    self.assertEqual("hand", game.state.cards[card.object_id].zone)
                    self.assertIn(card.ref, json.dumps(game.packet("pilot:A", full=True)))
                    for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                        self.assertNotIn(card.ref, json.dumps(game.packet(viewer, full=True)))
