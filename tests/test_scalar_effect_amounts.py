from __future__ import annotations

"""CR 107.1b/107.2/113.7a/608.2h: bound scalar information, not printed constants.

Expected contract: current information applies while the same referenced object
remains in its expected public zone; otherwise use its LKI, never a new
incarnation. Trigger quantities retain the committed event's actual amount.
Negative ordinary effect amounts become zero before the result's printed sign.
Unavailable rules information remains unsupported, rather than guessed zero.
"""

import json
import unittest
from types import SimpleNamespace
from copy import deepcopy
from unittest import mock
from pathlib import Path
import tempfile

from quorune.carddb import CardRecord
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.scalar_effect_amount_model import SCALAR_REFERENCE_CONTEXT, ScalarAmountOrigin, ScalarEffectAmountSpec
from quorune.scalar_effect_amounts import resolve_scalar_effect_amount, scalar_source_context, pin_scalar_characteristic_departures
from quorune.query_effect_amount_model import PublicQueryAmountError
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import register_generated_programs
from scripts.build_test_database import build_fixture_database
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
import test_linked_exile_return as action_helpers
import test_bound_effect_programs as bound_actions
import test_resolution_public_conditions as combat_actions
from quorune.record import authoritative_state_hash


def scalar_record(text: str, *, type_line: str = "Creature — Goblin") -> CardRecord:
    return CardRecord(
        oracle_id="fixture:scalar-effect-amount", name="Generic Scalar Fixture",
        mana_cost="{2}{G}", mana_value=3.0, type_line=type_line, oracle_text=text,
        power="2" if "Creature" in type_line else None,
        toughness="3" if "Creature" in type_line else None,
        loyalty=None, defense=None, colors=("G",), color_identity=("G",),
        keywords=(), produced_mana=(), layout="normal", released_at="2026-01-01",
        legalities={"commander": "legal"}, faces=(), raw={},
    )


class ScalarEffectAmountCompilerTests(unittest.TestCase):
    def test_postplacement_source_counter_quantity_is_shared_by_all_player_results(self):
        from quorune.compiler.public_query_effect_amounts import public_query_amount_shape_context

        oracle = (
            "At the beginning of your upkeep, put three charge counters on this enchantment. "
            "Then each player creates X Food tokens and this enchantment deals X damage to each player, "
            "where X is the number of charge counters on this enchantment."
        )
        ir = self.compile(oracle, type_line="Enchantment")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertIsNone(node.target_schema)
        placement, distribution, damage = node.effects
        self.assertEqual(("place_counters", "charge", 3), (placement["op"], placement["counter"], placement["amount"]))
        self.assertEqual("each_player", distribution["scope"])
        self.assertEqual("Food Token", distribution["token"]["name"])
        self.assertEqual("damage_fixed_set", damage["op"])
        self.assertEqual([{"kind": "players", "relation": "all"}], damage["groups"])
        self.assertEqual(distribution["token"]["quantity"], damage["amount"])
        self.assertEqual("charge", damage["amount"]["counter_name"])
        self.assertTrue(damage["amount"]["binding_id"])

        for altered_amount in ({"binding_id": "split-quantity"}, {"counter_name": "quest"}, {"coefficient": 2}):
            with self.subTest(altered_amount=altered_amount):
                changed = deepcopy(node.effects)
                changed[1]["token"]["quantity"].update(altered_amount)
                self.assertIsNone(public_query_amount_shape_context(changed, set(node.mechanics)))
        self.assertIsNone(public_query_amount_shape_context(
            (placement, damage, distribution), set(node.mechanics),
        ))

        for before, after in (
            ("Then each player", "Then each opponent"),
            ("damage to each player", "damage to each opponent"),
            ("number of charge", "number of quest"),
            ("counters on this enchantment.", "counters on target enchantment."),
            ("Then each player creates", "Then each player may create"),
        ):
            with self.subTest(excluded=after):
                self.assertTrue(self.compile(oracle.replace(before, after), type_line="Enchantment").material_residuals)
        with mock.patch(
            "quorune.compiler.source_counter_quantity_sequences._shared_all_player_results", return_value=None,
        ):
            self.assertTrue(self.compile(oracle, type_line="Enchantment").material_residuals)

    def test_target_mana_value_sequence_promotes_only_its_validated_fixed_shape(self):
        from dataclasses import replace
        from quorune.compiler.public_query_effect_amounts import public_query_amount_program_is_closed
        from quorune.semantics import SemanticRegistry

        record = scalar_record(
            "Destroy target creature or enchantment an opponent controls. "
            "You lose life equal to that permanent's mana value.", type_line="Sorcery",
        )
        registry = SemanticRegistry(include_builtin_packs=False)
        register_generated_programs(
            SimpleNamespace(rulings=lambda card: ()), registry, (record,),
            capability_registry=load_default_capability_registry(), capability_profile="commander_review",
            promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
        )
        program = registry.get(record.oracle_id + ":spell:front")
        self.assertEqual("trusted", program.trust_level)
        self.assertFalse(program.requires_arbiter)
        required = program.capability_dependencies
        self.assertTrue(public_query_amount_program_is_closed(program, required_dependencies=required))
        for capability in required:
            with self.subTest(missing=capability), self.assertRaises(ValueError):
                replace(program, capability_dependencies=tuple(c for c in required if c != capability))
        for change in ({"characteristic": "power"}, {"origin": "source_characteristic"}, {"extra": True}):
            with self.subTest(scalar=change):
                effects = deepcopy(program.effects)
                effects[1]["amount"].update(change)
                self.assertFalse(public_query_amount_program_is_closed(
                    replace(program, effects=effects), required_dependencies=required,
                ))
        with mock.patch("quorune.compiler.public_query_effect_amounts.scalar_amount_specs", return_value=()):
            self.assertFalse(public_query_amount_program_is_closed(program, required_dependencies=required))

    def test_typed_event_player_shapes_check_every_subscribed_occurrence(self):
        from quorune.compiler.event_player_results import _event_player, EVENT_PLAYER_RESULT_MECHANIC, EVENT_PLAYER_RESULT_CAPABILITY
        from quorune.rules.event_subscriptions import FixedEventSubscription, fixed_event_subscription_condition
        from quorune.rules.event_player_result_shapes import is_closed_fixed_event_player_result_program

        def condition(first, second):
            return fixed_event_subscription_condition((FixedEventSubscription(first), FixedEventSubscription(second)))

        # These are isolated typed binder/shape controls, not gameplay programs.
        compatible = condition('spell.cast', 'card.drawn')
        incompatible = condition('spell.cast', 'permanent.enter')
        for events, expected in ((compatible, '$context.player'), (incompatible, None)):
            binding = SimpleNamespace(event=SimpleNamespace(value='spell.cast'), event_condition=events, variant='typed-control')
            self.assertEqual(expected, _event_player(binding, 'that player'))
            self.assertEqual('$controller', _event_player(binding, 'you'))
            program = SimpleNamespace(event='spell.cast', event_condition=events,
                effects=({'op': 'draw', 'player': '$context.player', 'count': 1, 'private': True},),
                target_schema=None, coverage=(EVENT_PLAYER_RESULT_MECHANIC,),
                capability_dependencies=(EVENT_PLAYER_RESULT_CAPABILITY, 'zone.draw.library_to_hand'))
            self.assertEqual(expected is not None, is_closed_fixed_event_player_result_program(program))
        death_and_entry = SimpleNamespace(event=SimpleNamespace(value='creature.dies'),
            event_condition=condition('creature.dies', 'creature.enter'), variant='typed-control')
        self.assertIsNone(_event_player(death_and_entry, "that creature's controller"))
        invalid = {'event_subscriptions': [{'event': 'spell.cast', 'condition': None}]}
        malformed = SimpleNamespace(event=SimpleNamespace(value='spell.cast'), event_condition=invalid, variant='typed-control')
        self.assertIsNone(_event_player(malformed, 'that player'))
        missing_primary = SimpleNamespace(event=SimpleNamespace(value='creature.dies'),
            event_condition=compatible, variant='typed-control')
        for subject in ('that player', 'you', "that creature's controller"):
            self.assertIsNone(_event_player(missing_primary, subject))
        program.event_condition = compatible
        program.event = 'creature.dies'
        self.assertFalse(is_closed_fixed_event_player_result_program(program))

    def test_event_result_subject_and_occurrence_compatibility_matrix(self):
        cases = (
            ("Whenever a creature you control deals combat damage to a player, that creature's controller draws a card.", None),
            ("Whenever a creature enters, that creature's controller draws a card.", None),
            ("Whenever an opponent discards a card, that creature's controller draws a card.", None),
            ("Whenever an opponent casts a spell, that creature's controller draws a card.", None),
            ("Whenever a creature dies, that creature's controller draws a card.", '$context.previous_controller'),
            ("Whenever a creature dies, that creature\u2019s controller draws a card.", '$context.previous_controller'),
            ('Whenever a creature you control deals combat damage to a player, that player draws a card.', '$context.target'),
            ('Whenever a creature you control deals combat damage to a player, you draw a card.', '$controller'),
            ('Whenever a land an opponent controls enters, that player draws a card.', '$context.controller'),
            ('Whenever an opponent discards a card, that player draws a card.', '$context.previous_controller'),
            ('Whenever an opponent casts a spell, that player draws a card.', '$context.player'),
            ('Whenever one or more creatures attack, defending player draws a card.', None),
            ('Whenever a creature deals combat damage to a player, you draw a card.', None),
            ('Whenever a creature an opponent controls deals combat damage to a player, you draw a card.', None),
        )
        for text, player in cases:
            with self.subTest(text=text):
                ir = self.compile(text)
                if player is None:
                    self.assertNotEqual('exact', ir.status)
                    self.assertTrue(ir.material_residuals)
                else:
                    self.assertEqual('exact', ir.status, ir.material_residuals)
                    self.assertEqual(player, ir.faces[0].nodes[0].effects[0]['player'])
                    self.assertIsNone(ir.faces[0].nodes[0].target_schema)

    def test_event_counter_shape_preserves_mapping_attachment_references(self):
        from quorune.attachment_references import AttachmentReferenceSpec,AttachmentReferenceKind
        from quorune.rules.counter_placement_capability_shapes import fixed_counter_placement_node_capabilities
        from quorune.semantic_runtime.values import resolve_semantic_value
        reference=AttachmentReferenceSpec(AttachmentReferenceKind.ENCHANTED,'creature').to_dict()
        effect={'op':'place_counters','card':reference,'counter':'+1/+1','amount':1,'source':'$source'}
        required=fixed_counter_placement_node_capabilities(effects=(effect,),target_schema=None,mechanic_ids=('cr-122-counters',))
        self.assertEqual(('counter.producer.fixed_attached_effect','counter.producer.fixed_effect'),required)
        nested={'ordinary':'value'}
        self.assertEqual(nested,resolve_semantic_value(SimpleNamespace(),nested,SimpleNamespace()))

    def test_tapped_public_quantity_hidden_domain_dependencies_and_omission_fail_closed(self):
        from quorune.query_effect_amount_model import PublicQueryAmountSpec
        from quorune.rules.capabilities import CapabilityRegistry
        import json
        text='Draw a card for each tapped creature you control.'
        ir=self.compile(text,type_line='Sorcery');value=ir.faces[0].nodes[0].effects[0]['count']
        parsed=PublicQueryAmountSpec.from_dict(value);self.assertEqual(parsed,PublicQueryAmountSpec.from_dict(parsed.to_dict()))
        for zone in ('hand','graveyard'):
            altered=deepcopy(value);altered['quantity']['query']['zones']=[zone]
            with self.assertRaises(ValueError):PublicQueryAmountSpec.from_dict(altered)
        raw=json.loads((ROOT/'quorune/rules/capability-registry.json').read_text(encoding='utf-8'))
        next(row for row in raw['capabilities'] if row['id']=='quantity_expression.public_query_effect_amount').update(status='blocked',blockers=['currenttapquantitywithdrawn'])
        self.assertNotEqual('exact',compile_oracle_card(scalar_record(text,type_line='Sorcery'),capability_registry=CapabilityRegistry(raw)).status)
        with mock.patch('quorune.compiler.query_characteristic_templates._query_quantity_descriptor',return_value=None):
            self.assertNotEqual('exact',self.compile(text,type_line='Sorcery').status)

    def test_tapped_public_quantity_keeps_fixed_current_state_and_full_result(self):
        for text in ('Draw a card for each tapped creature you control.',
            'Draw X cards, where X is the number of untapped lands you control.'):
            ir=self.compile(text,type_line='Sorcery')
            self.assertEqual('exact',ir.status,ir.material_residuals)
            amount=ir.faces[0].nodes[0].effects[0]['count']
            self.assertIsInstance(amount['quantity']['query']['tapped'],bool)
        self.assertNotEqual('exact',self.compile('Draw a card for each tapped card in your hand.',type_line='Sorcery').status)

    def test_compound_tapped_counter_entry_schema_dependency_and_omission_fail_closed(self):
        import json
        from quorune.semantic_runtime.self_entry_counters import SelfTappedCounterEntryHandler
        from quorune.rules.capabilities import CapabilityRegistry
        text='This land enters tapped with two charge counters on it.'
        descriptor=self.compile(text,type_line='Land').faces[0].nodes[0].handlers[0]
        handler=SelfTappedCounterEntryHandler();handler.validate(descriptor)
        subject=SimpleNamespace(destination_controller='A',object_ref='entering')
        effect=handler.subject_replacement_effect(descriptor,subject=subject,component_id='printed-ability')
        self.assertEqual(2,len(effect.operations))
        for altered in ({**descriptor,'schema_version':True},{**descriptor,'schema_version':1},{**descriptor,'amount':True}):
            with self.assertRaises(ValueError):handler.validate(altered)
        for body in (text+' Draw a card.',text.replace('two','X')):
            self.assertNotEqual('exact',self.compile(body,type_line='Land').status)
        raw=json.loads((ROOT/'quorune/rules/capability-registry.json').read_text(encoding='utf-8'))
        next(row for row in raw['capabilities'] if row['id']=='zone.entry.tapped_state').update(status='blocked',blockers=['compoundentrytapauthoritywithdrawn'])
        self.assertNotEqual('exact',compile_oracle_card(scalar_record(text,type_line='Land'),capability_registry=CapabilityRegistry(raw)).status)

    def test_compound_tapped_entry_counters_form_one_complete_replacement(self):
        text='This land enters tapped with two charge counters on it.'
        ir=self.compile(text,type_line='Land')
        self.assertEqual('exact',ir.status,ir.material_residuals)
        self.assertEqual(1,len(ir.faces[0].nodes))
        descriptor=ir.faces[0].nodes[0].handlers[0]
        self.assertEqual('replacement.zone.self-tapped-counter-entry.v2',descriptor['handler_id'])
        self.assertEqual(2,descriptor['amount'])
        self.assertIn('zone.entry.tapped_state',ir.faces[0].nodes[0].capability_dependencies)

    def test_selected_tap_mana_dependency_and_malformed_choice_fail_closed(self):
        import json
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.semantic_runtime.mana_abilities import FixedManaSelectedCostAbilityHandler
        text='Tap three untapped Elves you control: Add {G}{G}{G}.'
        ir=self.compile(text);descriptor=ir.faces[0].nodes[0].handlers[0]
        handler=FixedManaSelectedCostAbilityHandler();spec=handler.validate(descriptor)
        self.assertEqual(3,spec.choices[0].count)
        for cap in ('activation.selected_tap.fixed','mana.activated.fixed_output'):
            raw=json.loads((ROOT/'quorune/rules/capability-registry.json').read_text(encoding='utf-8'))
            next(row for row in raw['capabilities'] if row['id']==cap).update(status='blocked',blockers=['tapmanacostauthoritywithdrawn'])
            self.assertNotEqual('exact',compile_oracle_card(scalar_record(text),capability_registry=CapabilityRegistry(raw)).status)
        with mock.patch('quorune.compiler.activated_mana_nodes.fixed_activated_tap_cost',side_effect=lambda ability:ability):
            self.assertNotEqual('exact',self.compile(text).status)
        for body in ('Tap X untapped creatures you control: Add {G}.','Tap an untapped creature: Add {G}.',
            'Tap an untapped creature you control: Add {G}. This creature deals 1 damage to you.'):
            self.assertNotEqual('exact',self.compile(body).status)

    def test_fixed_mana_selected_tap_retains_query_count_and_source_exclusion(self):
        for text,count,another in (('Tap three untapped Elves you control: Add {G}{G}{G}.',3,False),
            ('{T}, Tap an untapped creature you control: Add one mana of any color.',1,True)):
            ir=self.compile(text)
            self.assertEqual('exact',ir.status,ir.material_residuals)
            node=ir.faces[0].nodes[0];choice=node.handlers[0]['ability']['choices'][0]
            self.assertEqual(3,node.handlers[0]['schema_version'])
            self.assertEqual(count,choice['count']);self.assertEqual(another,choice['another'])
            self.assertIn('activation.selected_tap.fixed',node.capability_dependencies)

    def test_selected_mana_sacrifice_codec_capabilities_and_result_boundaries_fail_closed(self):
        import json
        from quorune.fixed_mana_abilities import FixedActivatedManaAbilitySpec
        from quorune.semantic_runtime.mana_abilities import FixedManaSelectedCostAbilityHandler
        from quorune.rules.capabilities import CapabilityRegistry
        text='Sacrifice a creature: Add one mana of any color.'
        ir=self.compile(text,type_line='Artifact');descriptor=ir.faces[0].nodes[0].handlers[0]
        handler=FixedManaSelectedCostAbilityHandler();spec=handler.validate(descriptor)
        self.assertEqual(spec,FixedActivatedManaAbilitySpec.from_dict(spec.to_dict()))
        self.assertEqual(spec.choices,spec.to_activated_ability().choices)
        for altered in ({**descriptor,'schema_version':True},{**descriptor,'schema_version':1},
            {**descriptor,'ability':{**descriptor['ability'],'choices':{}}},
            {**descriptor,'ability':{**descriptor['ability'],'choices':[{'kind':'random'}]}}):
            with self.assertRaises(ValueError):handler.validate(altered)
        for body in ('Sacrifice two creatures: Add one mana of any color.',
            'Discard a card at random: Add one mana of any color.',
            'Sacrifice a creature: Add {G}. This artifact deals 1 damage to you.'):
            self.assertNotEqual('exact',self.compile(body,type_line='Artifact').status)
        raw=json.loads((ROOT/'quorune/rules/capability-registry.json').read_text(encoding='utf-8'))
        next(row for row in raw['capabilities'] if row['id']=='activation.selected_zone_change.fixed').update(status='blocked',blockers=['selectedmanacostwithdrawn'])
        self.assertNotEqual('exact',compile_oracle_card(scalar_record(text,type_line='Artifact'),capability_registry=CapabilityRegistry(raw)).status)
        with mock.patch('quorune.compiler.activated_mana_nodes.fixed_activated_zone_change_cost',side_effect=lambda ability:ability):
            self.assertNotEqual('exact',self.compile(text,type_line='Artifact').status)

    def test_fixed_mana_sacrifice_choice_retains_typed_cost_and_modes(self):
        text='Sacrifice a creature: Add one mana of any color.'
        ir=self.compile(text,type_line='Artifact')
        self.assertEqual('exact',ir.status,ir.material_residuals)
        node=ir.faces[0].nodes[0];descriptor=node.handlers[0]
        self.assertEqual(3,descriptor['schema_version'])
        self.assertEqual('sacrifice_one',descriptor['ability']['choices'][0]['kind'])
        self.assertEqual(5,len(descriptor['ability']['modes']))
        self.assertIn('activation.selected_zone_change.fixed',node.capability_dependencies)
        ir=self.compile('Sacrifice a creature: Add {C}{C}.',type_line='Artifact')
        self.assertEqual('exact',ir.status,ir.material_residuals)
        self.assertEqual(1,len(ir.faces[0].nodes[0].handlers[0]['ability']['modes']))

    def test_combat_counter_set_query_rejects_unrepresented_state_combinations(self):
        import json
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.compiler.counter_placement_templates import fixed_counter_set_spec_is_closed
        from quorune.affected_permanents import AffectedPermanentSetSpec
        from quorune.object_predicate import ObjectQuerySpec,PermanentStatePredicateSpec
        spec=AffectedPermanentSetSpec(ObjectQuerySpec(zones=('battlefield',),types_all=('creature',),state_predicate=PermanentStatePredicateSpec(attacking=True)))
        self.assertTrue(fixed_counter_set_spec_is_closed(spec))
        from dataclasses import replace
        for state in (PermanentStatePredicateSpec(attacking=True,blocking=True),PermanentStatePredicateSpec(attacking=True,enchanted=True),PermanentStatePredicateSpec(attacking=True,entered_this_turn=True),PermanentStatePredicateSpec(attacking=False)):
            self.assertFalse(fixed_counter_set_spec_is_closed(replace(spec,query=replace(spec.query,state_predicate=state))))
        for text in ('Put a -1/-1 counter on each creature that attacked this turn.',
            'Put a -1/-1 counter on each attacking creature and untap it.'):
            self.assertNotEqual('exact',self.compile(text,type_line='Instant').status)
        text='Put a -1/-1 counter on each attacking creature.'
        raw=json.loads((ROOT/'quorune/rules/capability-registry.json').read_text(encoding='utf-8'))
        next(row for row in raw['capabilities'] if row['id']=='counter.producer.fixed_permanent_set_effect').update(status='blocked',blockers=['combatsetcounter authoritywithdrawn'])
        self.assertNotEqual('exact',compile_oracle_card(scalar_record(text,type_line='Instant'),capability_registry=CapabilityRegistry(raw)).status)
        with mock.patch('quorune.compiler.counter_resolution_effect_templates.fixed_counter_placement_set_effect_template',return_value=None):
            self.assertNotEqual('exact',self.compile(text,type_line='Instant').status)

    def test_fixed_combat_state_counter_sets_use_live_affected_query(self):
        for state in ('attacking','blocking'):
            text='Put a -1/-1 counter on each '+state+' creature.'
            ir=self.compile(text,type_line='Instant')
            self.assertEqual('exact',ir.status,ir.material_residuals)
            effect=ir.faces[0].nodes[0].effects[0]
            self.assertEqual('place_counters_on_set',effect['op'])
            self.assertTrue(effect['set']['query']['state_predicate'][state])

    def test_source_damage_counter_pronoun_reuses_incarnation_pinned_leaf(self):
        for text in ('Whenever this creature is dealt damage, put a +1/+1 counter on it.',
            'Whenever this creature deals combat damage to a player, put a +1/+1 counter on it.',
            'Whenever this creature deals combat damage to an opponent, put a +1/+1 counter on it.'):
            ir=self.compile(text)
            self.assertEqual('exact',ir.status,ir.material_residuals)
            self.assertEqual('$source.zone_object',ir.faces[0].nodes[0].effects[0]['card'])
        self.assertNotEqual('exact',self.compile('Whenever a creature is dealt damage, put a +1/+1 counter on it.').status)
        with mock.patch('quorune.compiler.source_self_effect_templates.normalized_source_result_body',return_value=None):
            self.assertNotEqual('exact',self.compile('Whenever this creature is dealt damage, put a +1/+1 counter on it.').status)

    def test_action_counter_snapshot_rejects_missing_incarnation_and_reentered_recipient(self):
        from quorune.event_counter_reference import event_counter_recipient_context,resolve_event_counter_recipient
        from quorune.rules.capabilities import CapabilityRegistry
        import json
        program=SimpleNamespace(effects=({'op':'place_counters','card':'$event.counter_object'},))
        with self.assertRaises(ValueError):event_counter_recipient_context(program,'damage.dealt',{'card':'body'})
        snapshot=event_counter_recipient_context(program,'damage.dealt',{'card':'body','source_logical_object_id':'old'})
        body=SimpleNamespace(ref='body',zone='battlefield',phased_out=False,logical_object_id='new')
        host=SimpleNamespace(state=SimpleNamespace(cards={'body':body}));item=SimpleNamespace(context=snapshot)
        self.assertIsNone(resolve_event_counter_recipient(host,item));body.logical_object_id='old'
        self.assertEqual('body',resolve_event_counter_recipient(host,item))
        text='Whenever a creature you control attacks, put a +1/+1 counter on it.'
        raw=json.loads((ROOT/'quorune/rules/capability-registry.json').read_text(encoding='utf-8'))
        next(row for row in raw['capabilities'] if row['id']=='counter.producer.fixed_event_object').update(status='blocked',blockers=['actioncounter authority withdrawn'])
        self.assertNotEqual('exact',compile_oracle_card(scalar_record(text),capability_registry=CapabilityRegistry(raw)).status)
        with mock.patch('quorune.compiler.event_counter_results.entry_event_counter_result',return_value=None):
            self.assertNotEqual('exact',self.compile(text).status)

    def test_public_attack_and_damage_counter_recipient_is_the_occurring_object(self):
        cases=(
            ('Whenever a creature you control attacks, put a +1/+1 counter on it.','$event.counter_object'),
            ('Whenever a Vampire you control deals combat damage to a player, put a +1/+1 counter on it.','$event.counter_object'),
        )
        for text,reference in cases:
            ir=self.compile(text)
            self.assertEqual('exact',ir.status,ir.material_residuals)
            self.assertEqual(reference,ir.faces[0].nodes[0].effects[0]['card'])
            self.assertIsNone(ir.faces[0].nodes[0].target_schema)
        ir=self.compile('Whenever a creature you control deals combat damage to a player, put that many +1/+1 counters on it.')
        self.assertEqual('exact',ir.status,ir.material_residuals)
        self.assertEqual('committed_event_amount',ir.faces[0].nodes[0].effects[0]['amount']['origin'])

    def test_entry_event_counter_reference_domain_dependency_and_omission_fail_closed(self):
        import json
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.semantic_runtime.values import resolve_semantic_value
        text='Whenever another creature you control enters, put a +1/+1 counter on that creature.'
        self.assertEqual('exact',self.compile(text).status)
        for cap in ('counter.producer.fixed_event_object','counter.producer.fixed_effect'):
            raw=json.loads((ROOT/'quorune/rules/capability-registry.json').read_text(encoding='utf-8'))
            next(row for row in raw['capabilities'] if row['id']==cap).update(status='blocked',blockers=['eventcounter authority withdrawn'])
            self.assertNotEqual('exact',compile_oracle_card(scalar_record(text),capability_registry=CapabilityRegistry(raw)).status)
        for altered in ('Whenever another creature dies, put a +1/+1 counter on that creature.',
            'Whenever one or more creatures enter, put a +1/+1 counter on it.',
            text+' Create a token.'):
            self.assertNotEqual('exact',self.compile(altered).status)
        with mock.patch('quorune.compiler.event_counter_results.entry_event_counter_result',return_value=None):
            self.assertNotEqual('exact',self.compile(text).status)
        card=SimpleNamespace(ref='entry',zone='battlefield',phased_out=False,logical_object_id='new')
        host=SimpleNamespace(state=SimpleNamespace(cards={'entry':card}))
        item=SimpleNamespace(context={'card':'entry','card_object_identity':'old'})
        self.assertIsNone(resolve_semantic_value(host,'$event.entry_object',item))
        item.context['card_object_identity']='new';self.assertEqual('entry',resolve_semantic_value(host,'$event.entry_object',item))
        item.context={}
        with self.assertRaises(ValueError):resolve_semantic_value(host,'$event.entry_object',item)

    def test_entry_event_counter_result_uses_entering_incarnation_without_a_target(self):
        for text in ('Whenever another creature you control enters, put a +1/+1 counter on that creature.',
            'Whenever another artifact you control enters, put two charge counters on it.'):
            ir=self.compile(text)
            self.assertEqual('exact',ir.status,ir.material_residuals)
            node=ir.faces[0].nodes[0]
            self.assertEqual('$event.entry_object',node.effects[0]['card'])
            self.assertIsNone(node.target_schema)
            self.assertIn('counter.producer.fixed_event_object',node.capability_dependencies)

    def test_event_controller_and_individual_attack_recipient_results_preserve_fields(self):
        from dataclasses import replace
        from quorune.oracle_ir import generated_programs
        from quorune.rules.event_player_result_shapes import is_closed_fixed_event_player_result_program
        cases=(
            ('Whenever a land an opponent controls enters, that player loses 2 life and you gain 2 life.','$context.controller'),
            ('Whenever a creature you control attacks, defending player loses 1 life and you gain 1 life.','$context.defending_player'),
            ('Whenever a creature dies, that creature\'s controller gains 1 life.','$context.previous_controller'),
        )
        for text,player in cases:
            ir=self.compile(text)
            self.assertEqual('exact',ir.status,ir.material_residuals)
            self.assertEqual(player,ir.faces[0].nodes[0].effects[0]['player'])
            self.assertIsNone(ir.faces[0].nodes[0].target_schema)
            program=generated_programs(type('NoRulings',(),{'rulings':lambda self,record:()})(),scalar_record(text),
                capability_registry=self.registry,capability_profile='commander_review',trust_level='trusted')[0]
            self.assertTrue(is_closed_fixed_event_player_result_program(program))
            self.assertFalse(is_closed_fixed_event_player_result_program(replace(program,event='spell.countered')))
        for text in ('Whenever one or more creatures you control attack, defending player loses 1 life.',
            'Whenever a creature enters, that creature\'s controller gains X life.'):
            self.assertNotEqual('exact',self.compile(text).status)

    def test_colored_fixed_prevention_schema_dependencies_and_omission_fail_closed(self):
        import json
        from quorune.semantic_runtime.damage_replacements import FixedDamagePreventionV2Handler
        from quorune.rules.capabilities import CapabilityRegistry
        text='If a red source would deal damage to you, prevent 2 of that damage.'
        ir=self.compile(text,type_line='Enchantment');descriptor=ir.faces[0].nodes[0].handlers[0]
        handler=FixedDamagePreventionV2Handler();node=handler.validate(descriptor)
        self.assertEqual(('R',),node.condition.source_colors_all)
        for altered in ({**descriptor,'schema_version':True},{**descriptor,'schema_version':1},
            {**descriptor,'modification':{'amount':True}},
            {**descriptor,'condition':{**descriptor['condition'],'source_colors_all':['purple']}}):
            with self.assertRaises(ValueError):handler.validate(altered)
        for altered in ('If a source of the chosen color would deal damage to you, prevent 2 of that damage.',
            text+' Draw a card.',text.replace('prevent 2','prevent X')):
            self.assertNotEqual('exact',self.compile(altered,type_line='Enchantment').status)
        raw=json.loads((ROOT/'quorune/rules/capability-registry.json').read_text(encoding='utf-8'))
        next(row for row in raw['capabilities'] if row['id']=='damage.prevention.static_fixed').update(status='blocked',blockers=['colored prevention authority withdrawn'])
        self.assertNotEqual('exact',compile_oracle_card(scalar_record(text,type_line='Enchantment'),capability_registry=CapabilityRegistry(raw)).status)
        with mock.patch('quorune.compiler.damage_templates._colored_fixed_prevention_handler',return_value=None):
            self.assertNotEqual('exact',self.compile(text,type_line='Enchantment').status)

    def test_fixed_prevention_colored_source_reuses_versioned_public_damage_predicate(self):
        for color,symbol in (('white','W'),('blue','U'),('black','B'),('red','R'),('green','G')):
            text='If a '+color+' source would deal damage to you, prevent 2 of that damage.'
            ir=self.compile(text,type_line='Enchantment')
            self.assertEqual('exact',ir.status,ir.material_residuals)
            descriptor=ir.faces[0].nodes[0].handlers[0]
            self.assertEqual('prevention.damage.fixed.v2',descriptor['handler_id'])
            self.assertEqual([symbol],descriptor['condition']['source_colors_all'])
            self.assertEqual(2,descriptor['modification']['amount'])

    def test_event_player_fixed_sequence_rejects_partial_and_unknown_recipient_clauses(self):
        from dataclasses import replace
        from quorune.oracle_ir import generated_programs
        from quorune.rules.event_player_result_shapes import is_closed_fixed_event_player_result_program,fixed_event_player_result_node_capabilities
        text='Whenever an opponent casts a noncreature spell, that player loses 2 life and you gain 2 life.'
        self.assertEqual('exact',self.compile(text).status)
        for body in (
            'that player loses 2 life and you gain X life.',
            'that player loses 2 life and another player gains 2 life.',
            'that player loses 2 life and you gain 2 life. Draw a card.',
            'that player loses 2 life and you may gain 2 life.',
        ):
            self.assertNotEqual('exact',self.compile('Whenever an opponent casts a noncreature spell, '+body).status)
        program=generated_programs(type('NoRulings',(),{'rulings':lambda self,record:()})(),scalar_record(text),
            capability_registry=self.registry,capability_profile='commander_review',trust_level='trusted')[0]
        self.assertTrue(is_closed_fixed_event_player_result_program(program))
        self.assertFalse(is_closed_fixed_event_player_result_program(replace(program,event='permanent.enter')))
        effects=tuple({**effect,'player':'$controller'} for effect in program.effects)
        self.assertFalse(fixed_event_player_result_node_capabilities(effects=effects,target_schema=None,mechanic_ids=program.coverage))

    def test_event_player_fixed_sequence_retains_each_recipient_and_printed_order(self):
        cases=(
            ('Whenever an opponent casts a noncreature spell, that player loses 2 life and you gain 2 life.',
                (('lose_life','$context.player','amount',2),('life','$controller','delta',2))),
            ('Whenever this creature attacks, defending player loses 1 life and you gain 1 life.',
                (('lose_life','$context.defending_player','amount',1),('life','$controller','delta',1))),
            ('Whenever this creature deals combat damage to a player, that player loses 1 life and you draw a card.',
                (('lose_life','$context.target','amount',1),('draw','$controller','count',1))),
        )
        for text,expected in cases:
            ir=self.compile(text)
            self.assertEqual('exact',ir.status,ir.material_residuals)
            node=ir.faces[0].nodes[0];self.assertIsNone(node.target_schema)
            self.assertEqual(len(expected),len(node.effects))
            for effect,(operation,player,field,value) in zip(node.effects,expected):
                self.assertEqual(operation,effect['op']);self.assertEqual(player,effect['player']);self.assertEqual(value,effect[field])
            self.assertIn('resolution.event_player.fixed_result',node.capability_dependencies)

    def test_fixed_affected_player_discard_generated_registration_promotes_closed_owner(self):
        from quorune.semantics import SemanticRegistry
        record=scalar_record('Target player discards two cards.',type_line='Sorcery')
        registry=SemanticRegistry()
        register_generated_programs(type('NoRulings',(),{'rulings':lambda self,record:()})(),registry,(record,),
            trust_level='provisional',capability_registry=self.registry,capability_profile='commander_review',
            promote_exact_effect_programs=True)
        programs=registry.programs_for_oracle(record.oracle_id)
        self.assertTrue(programs);self.assertTrue(all(p.trust_level=='trusted' for p in programs))
        from dataclasses import replace
        from quorune.rules.affected_player_discard_capability_shapes import is_closed_fixed_affected_player_discard_program
        self.assertTrue(is_closed_fixed_affected_player_discard_program(programs[0]))
        changed={**programs[0].effects[0],'players':['$context.player']}
        self.assertFalse(is_closed_fixed_affected_player_discard_program(replace(programs[0],effects=(changed,))))
        self.assertFalse(is_closed_fixed_affected_player_discard_program(replace(programs[0],capability_dependencies=(),capability_closure=None)))

    def test_fixed_event_player_result_partial_domain_dependency_and_omission_fail_closed(self):
        import json
        from quorune.rules.capabilities import CapabilityRegistry
        text='Whenever an opponent casts a spell, that player draws seven cards.'
        self.assertEqual('exact',self.compile(text).status)
        for cap in ('resolution.event_player.fixed_result','zone.draw.library_to_hand'):
            raw=json.loads((ROOT/'quorune/rules/capability-registry.json').read_text(encoding='utf-8'))
            next(row for row in raw['capabilities'] if row['id']==cap).update(status='blocked',blockers=['event player result withdrawn'])
            self.assertNotEqual('exact',compile_oracle_card(scalar_record(text),capability_registry=CapabilityRegistry(raw)).status)
        for altered in (
            'Whenever this creature deals damage, that player loses 1 life.',
            'Whenever one or more creatures attack, defending player loses 1 life.',
            text+' Exile that card.',
        ):
            self.assertNotEqual('exact',self.compile(altered).status)
        with mock.patch('quorune.compiler.event_player_results.fixed_event_player_result',return_value=None):
            self.assertNotEqual('exact',self.compile(text).status)
        from dataclasses import replace
        from quorune.oracle_ir import generated_programs
        from quorune.rules.event_player_result_shapes import is_closed_fixed_event_player_result_program
        program=generated_programs(type('NoRulings',(),{'rulings':lambda self,record:()})(),scalar_record(text),
            capability_registry=self.registry,capability_profile='commander_review',trust_level='trusted')[0]
        self.assertTrue(is_closed_fixed_event_player_result_program(program))
        self.assertFalse(is_closed_fixed_event_player_result_program(replace(program,event='permanent.enter')))

    def test_fixed_event_player_draw_and_life_results_are_untargeted_and_bound(self):
        cases=(
            ('Whenever an opponent casts a spell, that player draws seven cards.','draw','$context.player','count',7),
            ('Whenever an opponent discards a card, that player loses 2 life.','lose_life','$context.previous_controller','amount',2),
            ('Whenever this creature deals combat damage to a player, that player loses 1 life.','lose_life','$context.target','amount',1),
        )
        for text,operation,player,field,amount in cases:
            ir=self.compile(text)
            self.assertEqual('exact',ir.status,ir.material_residuals)
            node=ir.faces[0].nodes[0]
            self.assertIsNone(node.target_schema)
            self.assertEqual(operation,node.effects[0]['op']);self.assertEqual(player,node.effects[0]['player'])
            self.assertEqual(amount,node.effects[0][field])
            self.assertIn('resolution.event_player.fixed_result',node.capability_dependencies)

    def test_source_damage_amount_dependency_and_scalar_handoff_fail_closed(self):
        import json
        from quorune.rules.capabilities import CapabilityRegistry
        text='Whenever this creature deals combat damage to a player, draw that many cards.'
        self.assertEqual('exact',self.compile(text).status)
        for capability in ('quantity_expression.scalar_effect_amount','trigger.event.normalized_damage'):
            raw=json.loads((ROOT/'quorune/rules/capability-registry.json').read_text(encoding='utf-8'))
            next(row for row in raw['capabilities'] if row['id']==capability).update(status='blocked',blockers=['event amount dependency withdrawn'])
            self.assertNotEqual('exact',compile_oracle_card(scalar_record(text),capability_registry=CapabilityRegistry(raw)).status)
        with mock.patch('quorune.compiler.scalar_effect_amounts._AMOUNT_EVENTS',{'life.gained','damage.dealt','combat.damage.player'}):
            self.assertNotEqual('exact',self.compile(text).status)

    def test_source_damage_amount_broad_recipient_and_combat_receive_contrasts(self):
        from quorune.compiler.fixed_counter_trigger_nodes import fixed_counter_trigger_binding
        cases=(
            ('Whenever this creature deals damage, you gain that much life.','damage.dealt.self',None),
            ('Whenever this creature deals combat damage, you gain that much life.','damage.dealt.self',{'field':'combat','op':'eq','value':True}),
            ('Whenever this creature is dealt combat damage, you gain that much life.','combat.damage.received',{'all':[
                {'field':'target','op':'eq','value':'$source.ref'},{'field':'combat','op':'eq','value':True}]}),
        )
        for text,event,condition in cases:
            ir=self.compile(text)
            self.assertEqual('exact',ir.status,ir.material_residuals)
            node=ir.faces[0].nodes[0]
            self.assertEqual(event,node.event);self.assertEqual(condition,node.event_condition)
            self.assertEqual('committed_event_amount',node.effects[0]['delta']['origin'])
        for text in (
            'Whenever another creature deals damage, you gain that much life.',
            'Whenever this creature deals damage to the chosen player, you gain that much life.',
            'Whenever this creature is dealt combat damage, you gain life equal to damage prevented this way.',
        ):
            self.assertNotEqual('exact',self.compile(text).status)

    def test_source_damage_event_amount_keeps_subscription_identity_and_amount(self):
        text='Whenever this creature deals combat damage to a player, draw that many cards.'
        ir=self.compile(text)
        self.assertEqual('exact',ir.status,ir.material_residuals)
        node=ir.faces[0].nodes[0]
        self.assertEqual('damage.dealt.self',node.event)
        self.assertEqual('committed_event_amount',node.effects[0]['count']['origin'])
        self.assertEqual({'all':[{'field':'target_kind','op':'eq','value':'player'},
            {'field':'combat','op':'truthy','value':True},
            {'field':'source_logical_object_id','op':'eq','value':'$source.logical_object_id'}]},node.event_condition)

    def test_public_stat_aggregate_codec_dependencies_and_static_exclusions_fail_closed(self):
        import json
        from pathlib import Path
        from quorune.public_characteristic_aggregates import PublicCharacteristicAggregateSpec,current_public_characteristic_aggregate
        from quorune.object_predicate import ObjectQuerySpec
        from quorune.scalar_effect_amount_model import ScalarEffectAmountSpec
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.compiler.public_characteristic_aggregates import public_characteristic_aggregate
        spec=public_characteristic_aggregate('the greatest power among creatures you control')
        payload=spec.to_dict()
        self.assertEqual(spec,ScalarEffectAmountSpec.from_dict(payload))
        for field,value in (('schema_version',True),('origin','source_characteristic'),('aggregate',{}),('characteristic','power')):
            with self.assertRaises(ValueError):ScalarEffectAmountSpec.from_dict({**payload,field:value})
        for text in ('the greatest power among cards in your hand','the total toughness of creatures in your graveyard','the greatest power among other creatures you control',
            'the total power of equipped creatures you control','the greatest toughness among modified creatures you control'):
            self.assertIsNone(public_characteristic_aggregate(text))
        text='Draw X cards, where X is the greatest power among creatures you control.'
        ir=self.compile(text,type_line='Sorcery')
        self.assertEqual('exact',ir.status,ir.material_residuals)
        self.assertIn('quantity_expression.public_characteristic_aggregate',ir.faces[0].nodes[0].capability_dependencies)
        from quorune.card_programs import compile_card_program,bind_card_program_runtime
        database=type('NoRulings',(),{'rulings':lambda self,record:()})()
        program=compile_card_program(database,scalar_record(text,type_line='Sorcery'),capability_registry=self.registry,capability_profile='commander_review',trust_level='trusted')
        self.assertTrue(bind_card_program_runtime(program,capability_registry=self.registry,profile='commander_review')['strict_capability_ready'])
        raw=json.loads((Path(__file__).parents[1]/'quorune/rules/capability-registry.json').read_text(encoding='utf-8'))
        changed=deepcopy(raw)
        next(row for row in changed['capabilities'] if row['id']=='quantity_expression.public_characteristic_aggregate').update(status='blocked',blockers=['aggregate producer withdrawn'])
        self.assertNotEqual('exact',compile_oracle_card(scalar_record(text,type_line='Sorcery'),capability_registry=CapabilityRegistry(changed)).status)
        with mock.patch('quorune.compiler.public_characteristic_aggregates.public_characteristic_aggregate',return_value=None):
            self.assertNotEqual('exact',self.compile(text,type_line='Sorcery').status)

    def test_public_stat_aggregate_total_maximum_empty_negative_and_unavailable_contrasts(self):
        from dataclasses import replace
        from types import SimpleNamespace
        from quorune.public_characteristic_aggregates import PublicCharacteristicAggregateSpec,current_public_characteristic_aggregate
        from quorune.object_predicate import ObjectQuerySpec
        from quorune.characteristic_evaluation import type_parts
        from quorune.scalar_effect_amount_model import ScalarAmountOrigin,ScalarEffectAmountSpec
        from quorune.scalar_effect_amounts import resolve_scalar_effect_amount
        from quorune.model import CardInstance
        cards={};values={}
        for index,(controller,power,kind,phased) in enumerate((('A','5','Creature — Wolf',False),('A','-3','Creature — Wolf',False),('B','20','Creature — Wolf',False),('A','30','Creature — Wolf',True),('A',None,'Artifact',False))):
            card=CardInstance(str(index),'R'+str(index),'fixture','Generic Aggregate Body',controller,controller,'battlefield')
            card.phased_out=phased;cards[card.object_id]=card
            values[card.object_id]={'type_line':kind,'power':power,'toughness':'2','mana_value':0,'colors':[],'keywords':[]}
        host=SimpleNamespace(state=SimpleNamespace(cards=cards,players={'A':object(),'B':object()}),
            _effective_card_data=lambda card:values[card.object_id],_type_parts=type_parts)
        total=PublicCharacteristicAggregateSpec('power','sum','source_controller',ObjectQuerySpec(zones=('battlefield',),types_all=('creature',)))
        maximum=replace(total,reduction='maximum')
        self.assertEqual(2,current_public_characteristic_aggregate(host,'A',total))
        self.assertEqual(5,current_public_characteristic_aggregate(host,'A',maximum))
        self.assertEqual(20,current_public_characteristic_aggregate(host,'B',maximum))
        self.assertEqual(0,current_public_characteristic_aggregate(host,'A',replace(total,query=ObjectQuerySpec(zones=('battlefield',),types_all=('creature',),subtypes_all=('elf',)))))
        spec=ScalarEffectAmountSpec(ScalarAmountOrigin.PUBLIC_AGGREGATE,schema_version=3,aggregate=total)
        self.assertEqual(spec,ScalarEffectAmountSpec.from_dict(spec.to_dict()))
        values['0']['power']='-5'
        item=SimpleNamespace(context={},controller='A')
        self.assertEqual(0,resolve_scalar_effect_amount(host,spec.to_dict(),item))
        values['0']['power']=None
        with self.assertRaises(ValueError):current_public_characteristic_aggregate(host,'A',total)

    def test_public_stat_aggregate_compiles_as_resolution_producer_with_its_query(self):
        text='Draw X cards, where X is the greatest power among creatures you control.'
        ir=self.compile(text,type_line='Sorcery')
        self.assertEqual('exact',ir.status,ir.material_residuals)
        effects=ir.faces[0].nodes[0].effects
        amount=next(value for value in effects if value['op']=='draw')['count']
        self.assertEqual(3,amount['schema_version'])
        self.assertEqual('public_characteristic_aggregate',amount['origin'])
        self.assertEqual('maximum',amount['aggregate']['reduction'])
        self.assertEqual('source_controller',amount['aggregate']['controller_relation'])
        self.assertEqual(['creature'],amount['aggregate']['query']['types_all'])

    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()

    def compile(self, text, *, type_line="Creature — Goblin"):
        return compile_oracle_card(
            scalar_record(text, type_line=type_line), capability_registry=self.registry,
            capability_profile="commander_review",
        )

    def test_referenced_and_sealed_quantities_lower_through_existing_results(self):
        cases = (
            ("{G}: This creature gets +X/+X until end of turn, where X is its power.", "Creature — Goblin"),
            ("When this creature dies, draw cards equal to its power.", "Creature — Goblin"),
            ("Whenever another creature you control enters, you gain life equal to its toughness.", "Enchantment"),
            ("Target creature gets +X/+X until end of turn, where X is its power.", "Instant"),
            ("Whenever you gain life, target opponent loses that much life.", "Enchantment"),
            ("Whenever this creature is dealt damage, create that many 1/1 green Insect creature tokens with flying.", "Creature — Goblin"),
            ("{G}: Target opponent loses X life, where X is the amount of life you gained this turn.", "Artifact"),
        )
        for text, type_line in cases:
            with self.subTest(text=text):
                compiled = self.compile(text, type_line=type_line)
                self.assertEqual("exact", compiled.status)
                self.assertFalse(compiled.material_residuals)

    def test_open_ambiguous_and_cost_quantities_stay_residual(self):
        for text in (
            "Draw X cards, where X is the greatest power among cards in your hand.",
            "Destroy target creature with mana value X, where X is this creature's power.",
            "Target creature gets +X/+X until end of turn, where X is the chosen creature's power.",
            "Draw that many cards.",
        ):
            with self.subTest(text=text):
                self.assertNotEqual("exact", self.compile(text, type_line="Instant").status)
        self.assertNotEqual("exact", self.compile("When this creature enters, tap up to one target creature. You gain life equal to that creature's power.").status)

    def test_scalar_target_corpus_assurance_preserves_exact_source_and_shape(self):
        from quorune.compiler.target_effect_corpus_assurance import TargetEffectCorpusCollector
        from dataclasses import replace
        for text, type_line in (
            ("{G}: Target creature gets +X/+X until end of turn, where X is this creature's power.", "Creature — Goblin"),
            ("Target creature gets +X/+X until end of turn, where X is its power.", "Instant"),
        ):
            with self.subTest(text=text):
                record=scalar_record(text,type_line=type_line)
                ir=self.compile(text,type_line=type_line)
                self.assertEqual("exact",ir.status)
                collector=TargetEffectCorpusCollector()
                collector.observe(record,ir)
                # Altering the producer after lowering must still be rejected.
                node=ir.faces[0].nodes[0]
                changed=deepcopy(node.effects)
                changed[0]["power"]["characteristic"]="toughness"
                bad_face=replace(ir.faces[0],nodes=(replace(node,effects=changed),))
                with self.assertRaises(ValueError):
                    TargetEffectCorpusCollector().observe(record,replace(ir,faces=(bad_face,)))


class ScalarEffectAmountValueTests(unittest.TestCase):
    def test_discard_history_quantity_filters_locked_controller_and_rejects_unknown(self):
        from quorune.model import TurnHistory,TurnHistoryEvent
        history=TurnHistory(turn_sequence=1,events=[TurnHistoryEvent(kind='card_discarded',actor='A'),
            TurnHistoryEvent(kind='card_discarded',actor='B'),TurnHistoryEvent(kind='card_discarded',actor='A')])
        host=SimpleNamespace(state=SimpleNamespace(turn_history=history,turn_sequence=1))
        item=SimpleNamespace(controller='A',context={})
        spec=ScalarEffectAmountSpec(ScalarAmountOrigin.HISTORY,history_fact='cards_discarded')
        self.assertEqual(2,resolve_scalar_effect_amount(host,spec.to_dict(),item))
        item.controller='B';self.assertEqual(1,resolve_scalar_effect_amount(host,spec.to_dict(),item))
        host.state.turn_history=None
        with self.assertRaises(PublicQueryAmountError):resolve_scalar_effect_amount(host,spec.to_dict(),item)

    def host_and_item(self, power=2):
        card = SimpleNamespace(object_id="source-id", logical_object_id="source:1", ref="SOURCE",
            zone="battlefield", controller="A", owner="A", phased_out=False, annotations={}, counters={})
        data = {"type_line":"Creature — Goblin", "power":str(power), "toughness":"3", "mana_value":3.0}
        spec = ScalarEffectAmountSpec(ScalarAmountOrigin.SOURCE, characteristic="power")
        effects = ({"op":"apply_source_characteristics_until_end_of_turn", "power":spec.to_dict(), "toughness":0},)
        item = SimpleNamespace(controller="A", ref="STACK", source_object_id=card.object_id,
            card_object_id=None, targets=[], semantic_key="program", context={"source_logical_object_id":card.logical_object_id})
        host = SimpleNamespace(state=SimpleNamespace(cards={card.object_id:card}, stack=[item]),
            _effective_card_data=lambda obj:data, _type_parts=lambda value:({"creature"}, {"goblin"}, set()),
            semantics=SimpleNamespace(get=lambda key:SimpleNamespace(effects=effects)))
        item.context.update(scalar_source_context(host,card,effects))
        return host, item, card, data, spec

    def reference_fixture(self, origin):
        host, item, card, data, _ = self.host_and_item()
        card.zone_change_counter = 0
        spec = ScalarEffectAmountSpec(origin, characteristic="power")
        effects = ({"op": "gain_life", "amount": spec.to_dict()},)
        host.semantics = SimpleNamespace(get=lambda _key: SimpleNamespace(effects=effects))
        if origin is ScalarAmountOrigin.TARGET:
            item.targets = [card.ref]
            item.context = {"target_snapshots": {card.ref: {"zone_change_counter": 0}}}
        elif origin is ScalarAmountOrigin.EVENT_OBJECT:
            item.context = {"event_context": {
                "card": card.ref, "card_object_identity": card.logical_object_id,
                "power": 2, "toughness": 3, "mana_value": 3.0,
            }}
        return host, item, card, data, spec

    def test_departure_pin_does_not_read_or_cache_unrelated_references(self):
        for origin in (ScalarAmountOrigin.SOURCE, ScalarAmountOrigin.TARGET, ScalarAmountOrigin.EVENT_OBJECT):
            for group_size in (0, 1, 2):
                with self.subTest(origin=origin.value, group_size=group_size):
                    host, item, source, _, _ = self.reference_fixture(origin)
                    source.phased_out = True
                    unrelated = [SimpleNamespace(
                        object_id=f"other-{index}", ref=f"OTHER-{index}",
                        logical_object_id=f"other-{index}:1", zone="battlefield",
                    ) for index in range(group_size)]
                    host.state.cards.update((card.object_id, card) for card in unrelated)
                    before = deepcopy(item.context)
                    with mock.patch.object(host, "_effective_card_data") as evaluate:
                        pin_scalar_characteristic_departures(host, unrelated)
                    evaluate.assert_not_called()
                    self.assertEqual(before, item.context)

    def test_relevant_departures_pin_immediate_lki_for_each_reference_origin(self):
        for origin in (ScalarAmountOrigin.SOURCE, ScalarAmountOrigin.TARGET, ScalarAmountOrigin.EVENT_OBJECT):
            with self.subTest(origin=origin.value):
                host, item, source, data, spec = self.reference_fixture(origin)
                data["power"] = "5"
                pin_scalar_characteristic_departures(host, [source])
                source.zone = "graveyard"
                source.logical_object_id = "source:2"
                source.zone_change_counter = 1
                data["power"] = "99"
                self.assertEqual(5, resolve_scalar_effect_amount(host, spec.to_dict(), item))

    def test_departed_and_reentered_references_do_not_pin_new_incarnations(self):
        for origin in (ScalarAmountOrigin.SOURCE, ScalarAmountOrigin.TARGET, ScalarAmountOrigin.EVENT_OBJECT):
            for zone in ("graveyard", "battlefield"):
                with self.subTest(origin=origin.value, zone=zone):
                    host, item, source, _, spec = self.reference_fixture(origin)
                    # Capture the old incarnation, then construct its later state.
                    self.assertEqual(2, resolve_scalar_effect_amount(host, spec.to_dict(), item))
                    source.zone = zone
                    source.logical_object_id = "source:2"
                    source.zone_change_counter = 1
                    before = deepcopy(item.context)
                    with mock.patch.object(host, "_effective_card_data") as evaluate:
                        pin_scalar_characteristic_departures(host, [source])
                    evaluate.assert_not_called()
                    self.assertEqual(before, item.context)

    def test_multiple_pending_items_only_update_the_departing_reference(self):
        host, relevant, source, data, spec = self.reference_fixture(ScalarAmountOrigin.SOURCE)
        data["power"] = "5"
        unrelated_source = SimpleNamespace(
            object_id="unrelated-source", ref="UNRELATED-SOURCE", logical_object_id="unrelated:1",
            zone="battlefield", phased_out=True, annotations={}, counters={},
        )
        unrelated = SimpleNamespace(
            controller="B", ref="UNRELATED-STACK", source_object_id=unrelated_source.object_id,
            card_object_id=None, targets=[], semantic_key="program",
            context={"source_logical_object_id": unrelated_source.logical_object_id},
        )
        host.state.cards[unrelated_source.object_id] = unrelated_source
        host.state.stack.append(unrelated)
        before = deepcopy(unrelated.context)
        pin_scalar_characteristic_departures(host, [source])
        self.assertEqual(before, unrelated.context)
        self.assertEqual(5, relevant.context[SCALAR_REFERENCE_CONTEXT]["source"]["power"])

    def test_zone_owner_restores_all_contexts_after_relevant_pin_failure(self):
        from quorune.errors import StateInvariantError
        from quorune.zone_transitions import ZoneTransitionOwner

        host, item, source, data, _ = self.reference_fixture(ScalarAmountOrigin.SOURCE)
        data["power"] = "5"
        malformed = SimpleNamespace(
            controller="A", ref="MALFORMED-STACK", source_object_id=source.object_id,
            card_object_id=None, targets=[], semantic_key="program",
            context={"source_logical_object_id": source.logical_object_id, SCALAR_REFERENCE_CONTEXT: []},
        )
        host.state.stack.append(malformed)
        host.state.pending_trigger_batches = []
        host.state.delayed_triggers = []
        before = [deepcopy(pending.context) for pending in host.state.stack]
        with self.assertRaisesRegex(StateInvariantError, "continuation is malformed"):
            ZoneTransitionOwner(host).pin_characteristic_departures([source])
        self.assertEqual(before, [pending.context for pending in host.state.stack])

    def test_simultaneous_relevant_references_use_the_complete_pre_event_state(self):
        host, first, source, _, _ = self.reference_fixture(ScalarAmountOrigin.SOURCE)
        second_source = SimpleNamespace(
            object_id="second-source", ref="SECOND-SOURCE", logical_object_id="second:1",
            zone="battlefield", phased_out=False, annotations={}, counters={},
        )
        second = SimpleNamespace(
            controller="B", ref="SECOND-STACK", source_object_id=second_source.object_id,
            card_object_id=None, targets=[], semantic_key="program",
            context={"source_logical_object_id": second_source.logical_object_id},
        )
        host.state.cards[second_source.object_id] = second_source
        host.state.stack.append(second)

        def current_characteristics(card):
            self.assertTrue(all(member.zone == "battlefield" for member in (source, second_source)))
            return {"type_line": "Creature — Goblin", "power": "5" if card is source else "7",
                    "toughness": "3", "mana_value": 3.0}

        host._effective_card_data = current_characteristics
        pin_scalar_characteristic_departures(host, [source, second_source])
        self.assertEqual(5, first.context[SCALAR_REFERENCE_CONTEXT]["source"]["power"])
        self.assertEqual(7, second.context[SCALAR_REFERENCE_CONTEXT]["source"]["power"])

    def test_unrelated_departure_relevance_mutant_is_killed(self):
        host, item, source, _, _ = self.reference_fixture(ScalarAmountOrigin.SOURCE)
        source.phased_out = True
        unrelated = SimpleNamespace(
            object_id="unrelated", ref="UNRELATED", logical_object_id="unrelated:1", zone="battlefield",
        )
        host.state.cards[unrelated.object_id] = unrelated
        with mock.patch("quorune.scalar_effect_amounts._reference_identity",
                        return_value=(unrelated.object_id, unrelated.logical_object_id, "battlefield")):
            with self.assertRaisesRegex(PublicQueryAmountError, "phased out"):
                pin_scalar_characteristic_departures(host, [unrelated])

    def test_own_phased_reference_remains_explicitly_unavailable(self):
        for origin in (ScalarAmountOrigin.SOURCE, ScalarAmountOrigin.TARGET, ScalarAmountOrigin.EVENT_OBJECT):
            with self.subTest(origin=origin.value):
                host, item, source, _, spec = self.reference_fixture(origin)
                source.phased_out = True
                with self.assertRaisesRegex(PublicQueryAmountError, "phased out"):
                    resolve_scalar_effect_amount(host, spec.to_dict(), item)

    def test_current_then_immediate_departure_lki_never_reads_new_incarnation(self):
        host,item,card,data,spec = self.host_and_item()
        data["power"]="5"
        self.assertEqual(5,resolve_scalar_effect_amount(host,spec.to_dict(),item))
        pin_scalar_characteristic_departures(host,[card])
        card.logical_object_id="source:2"
        data["power"]="99"
        self.assertEqual(5,resolve_scalar_effect_amount(host,spec.to_dict(),item))

    def test_negative_ordinary_amount_zero_and_signed_result_coefficients(self):
        host,item,card,data,spec = self.host_and_item(-2)
        self.assertEqual(0,resolve_scalar_effect_amount(host,spec.to_dict(),item))
        negative = ScalarEffectAmountSpec(ScalarAmountOrigin.SOURCE, characteristic="power", coefficient=-1)
        self.assertEqual(0,resolve_scalar_effect_amount(host,negative.to_dict(),item))
        data["power"]="4"
        self.assertEqual(-4,resolve_scalar_effect_amount(host,negative.to_dict(),item))

    def test_declaration_freezes_once_but_independent_reads_remain_live(self):
        host,item,card,data,spec = self.host_and_item()
        declared = ScalarEffectAmountSpec(ScalarAmountOrigin.SOURCE, characteristic="power", binding_id="instruction:x")
        self.assertEqual(2,resolve_scalar_effect_amount(host,declared.to_dict(),item))
        data["power"]="7"
        self.assertEqual(2,resolve_scalar_effect_amount(host,declared.to_dict(),item))
        self.assertEqual(7,resolve_scalar_effect_amount(host,spec.to_dict(),item))
        saved = deepcopy(item.context)
        item.context=deepcopy(saved)
        self.assertEqual(2,resolve_scalar_effect_amount(host,declared.to_dict(),item))

    def test_committed_event_amount_is_not_current_life_or_damage_request(self):
        host,item,card,data,spec = self.host_and_item()
        item.context["amount"]=3
        event = ScalarEffectAmountSpec(ScalarAmountOrigin.EVENT_AMOUNT)
        self.assertEqual(3,resolve_scalar_effect_amount(host,event.to_dict(),item))
        item.context["amount"]=True
        with self.assertRaises(PublicQueryAmountError):
            resolve_scalar_effect_amount(host,event.to_dict(),item)

    def test_malformed_descriptor_and_unavailable_characteristics_fail_closed(self):
        host,item,card,data,spec = self.host_and_item()
        for changes in ({"schema_version":True},{"coefficient":True},{"origin":"unknown"},{"extra":1}):
            with self.subTest(changes=changes),self.assertRaises(PublicQueryAmountError):
                resolve_scalar_effect_amount(host,{**spec.to_dict(),**changes},item)
        data["power"]="*"
        with self.assertRaises(PublicQueryAmountError):
            resolve_scalar_effect_amount(host,spec.to_dict(),item)

    def test_reentered_current_object_mutation_is_killed(self):
        def read_new_object(host,item,spec,*,use_phased_source_lki=False):
            from quorune.scalar_effect_amounts import _snapshot
            return _snapshot(host,host.state.cards[item.source_object_id])
        case = ScalarEffectAmountValueTests("test_current_then_immediate_departure_lki_never_reads_new_incarnation")
        with mock.patch("quorune.scalar_effect_amounts._reference",side_effect=read_new_object):
            with self.assertRaises(AssertionError):
                case.test_current_then_immediate_departure_lki_never_reads_new_incarnation()


class ScalarEffectAmountActionTests(unittest.TestCase):
    session = action_helpers.LinkedExileReturnActionTests.session
    add = action_helpers.LinkedExileReturnActionTests.add
    seal = action_helpers.LinkedExileReturnActionTests.seal
    cast = action_helpers.LinkedExileReturnActionTests.cast
    finish = action_helpers.LinkedExileReturnActionTests.finish
    replay = action_helpers.LinkedExileReturnActionTests.replay

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "scalar.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/linked-exile-return-cards.json",
                               ROOT / "tests/fixtures/scalar-effect-amount-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.deck = DeckDefinition("Generic scalar",[DeckEntry("Generic Blink Commander",1,"commander"),
            DeckEntry("Generic Blink Plains",15)],["Generic Blink Commander"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def register(self, session):
        register_generated_programs(self.db,session.engine.semantics,
            tuple(record for record in self.db.iter_cards() if record.oracle_text),
            trust_level="provisional",capability_registry=load_default_capability_registry(),
            capability_profile="commander_review",promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True)

    def activate(self, session, source, targets=()):
        session.engine.pump()
        decision = session.packet("pilot:A",full=True)["decision"]
        action = next(action for action in decision["ctx"]["legal"]["actions"]
            if action.get("source")==source.ref and action["id"].startswith("activate:"))
        result = session.act("pilot:A",{"action_id":action["id"],"targets":list(targets),"pay":"auto"})
        self.assertTrue(result.ok,result.summary)

    def test_unrelated_phased_scalar_does_not_reject_actual_destroy_and_replays(self):
        """Real commands from a constructed checkpoint, not a phasing action.

        The phased status here is fixture setup. The pending ability is created
        through its actual registered activation before the checkpoint setup.
        Only the later, unrelated movement is claimed as supported behavior.
        """
        session = self.session(24500120)
        self.register(session)
        source = self.add(session, "Generic Scalar Source Life", "UNRELATED-SCALAR", zone="battlefield")
        victim = self.add(session, "Generic Blink Victim", "UNRELATED-VICTIM", zone="battlefield")
        spell = self.add(session, "Generic Blink Destroy", "UNRELATED-DESTROY")
        self.activate(session, source)
        self.assertEqual(1, len(session.state.stack))
        source.phased_out = True
        # Reissue the original priority offer for the constructed phasing
        # state before the unrelated action starts.
        session.engine.permissions.invalidate_current()
        self.seal(session)
        scalar_context = deepcopy(session.state.stack[0].context)
        self.cast(session, spell, [victim.ref])
        for _ in range(20):
            if session.state.cards[victim.object_id].zone == "graveyard":
                break
            session.engine.pump()
            principal = session.pending_principals()[0]
            decision = session.packet(principal, full=True)["decision"]
            self.assertEqual("priority", decision["kind"])
            result = session.act(principal, {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.assertEqual("graveyard", session.state.cards[victim.object_id].zone)
        self.assertEqual("graveyard", session.state.cards[spell.object_id].zone)
        self.assertEqual(1, len(session.state.stack))
        self.assertEqual(scalar_context, session.state.stack[0].context)
        self.assertTrue(session.state.cards[source.object_id].phased_out)
        self.assertIsNone(session.engine._semantic_pause_annotation())
        self.replay(session)

    def _unrelated_scalar_movement_checkpoint(self, seed, spell_name, victim_count):
        """Create a real pending activation plus labeled unsupported-state setup."""
        session = self.session(seed)
        self.register(session)
        source = self.add(session, "Generic Scalar Source Life", "PENDING-SCALAR", zone="battlefield")
        victims = [self.add(session, "Generic Blink Victim", f"MOVING-{index}", zone="battlefield")
                   for index in range(victim_count)]
        spell = self.add(session, spell_name, "MOVEMENT-SPELL")
        self.activate(session, source)
        source.phased_out = True
        session.engine.permissions.invalidate_current()
        self.seal(session)
        context = deepcopy(session.state.stack[0].context)
        self.cast(session, spell, [card.ref for card in victims])
        for _ in range(20):
            if len(session.state.stack) == 1:
                break
            session.engine.pump()
            principal = session.pending_principals()[0]
            result = session.act(principal, {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.assertEqual(1, len(session.state.stack))
        self.assertEqual(context, session.state.stack[0].context)
        self.assertTrue(session.state.cards[source.object_id].phased_out)
        self.assertEqual("graveyard", session.state.cards[spell.object_id].zone)
        self.assertIsNone(session.engine._semantic_pause_annotation())
        return session, victims

    def test_unrelated_phased_scalar_preserves_actual_single_return_and_replay(self):
        session, victims = self._unrelated_scalar_movement_checkpoint(
            24500121, "Generic Blink Bounce", 1,
        )
        self.assertEqual("hand", session.state.cards[victims[0].object_id].zone)
        self.replay(session)

    def test_unrelated_phased_scalar_preserves_actual_group_blink_and_replay(self):
        session, victims = self._unrelated_scalar_movement_checkpoint(
            24500122, "Generic Group Blink", 2,
        )
        for victim in victims:
            current = session.state.cards[victim.object_id]
            self.assertEqual("battlefield", current.zone)
            self.assertEqual(2, current.zone_change_counter)
        self.replay(session)

    def finish_with_targets(self, session, chosen="B"):
        for _ in range(50):
            if not session.state.stack and not session.state.pending_trigger_batches:
                return
            session.engine.pump()
            principal=session.pending_principals()[0]
            decision=session.packet(principal,full=True)["decision"]
            if decision["kind"]=="semantic.target":
                response={"action_id":"choose","targets":{"target_0":[chosen]}}
            else:
                self.assertEqual("priority",decision["kind"])
                response={"action_id":"pass"}
            result=session.act(principal,response)
            self.assertTrue(result.ok,result.summary)
        self.fail("Scalar fixture did not finish")

    def test_trusted_scalar_actions_controller_privacy_and_replay(self):
        session = self.session(24500001)
        self.register(session)
        source = self.add(session,"Generic Scalar Self","SCALAR-SOURCE",zone="battlefield")
        spell = self.add(session,"Generic Scalar Target","SCALAR-SPELL")
        self.seal(session)
        self.activate(session,source)
        self.finish(session)
        self.assertEqual(4,session.engine._numeric_stat(source.object_id,"power"))
        before=authoritative_state_hash(session.state)
        land=next(card for card in session.state.cards.values() if card.owner=="A" and card.printed_name=="Generic Blink Plains")
        rejected=session.act("pilot:A",{"action_id":"cast:"+spell.ref,"targets":[land.ref],"pay":"auto"})
        self.assertFalse(rejected.ok)
        self.assertEqual(before,authoritative_state_hash(session.state))
        self.cast(session,spell,[source.ref])
        self.finish(session)
        self.assertEqual(8,session.engine._numeric_stat(source.object_id,"power"))
        for seat in "BCD":
            packet = session.packet("pilot:"+seat,full=True)
            self.assertNotIn("authoritative_checkpoint",packet)
        self.replay(session)

    def test_trusted_scalar_source_departure_reentry_and_replay(self):
        session = self.session(24500002)
        self.register(session)
        source = self.add(session,"Generic Scalar Source Life","SCALAR-LKI",zone="battlefield")
        response = self.add(session,"Generic Immediate Blink","SCALAR-BLINK")
        growth = self.add(session,"Generic Scalar Target","SCALAR-GROWTH")
        self.seal(session)
        before_life = session.state.players["A"].life
        self.activate(session,source)
        old_identity = source.logical_object_id
        self.cast(session,growth,[source.ref])
        for _ in range(20):
            if len(session.state.stack)==1:
                break
            session.engine.pump()
            principal=session.pending_principals()[0]
            result=session.act(principal,{"action_id":"pass"})
            self.assertTrue(result.ok,result.summary)
        self.assertEqual(4,session.engine._numeric_stat(source.object_id,"power"))
        self.cast(session,response,[source.ref])
        for _ in range(20):
            if len(session.state.stack)==1:
                break
            session.engine.pump()
            principal=session.pending_principals()[0]
            result=session.act(principal,{"action_id":"pass"})
            self.assertTrue(result.ok,result.summary)
        self.assertNotEqual(old_identity,session.state.cards[source.object_id].logical_object_id)
        self.finish(session)
        self.assertEqual(before_life+4,session.state.players["A"].life)
        self.replay(session)

    def test_trusted_committed_damage_amount_after_prevention_and_replay(self):
        session=self.session(24500003)
        self.register(session)
        observer=self.add(session,"Generic Scalar Damage Observer","DAMAGE-OBSERVER",zone="battlefield")
        prevention=self.add(session,"Generic Scalar Prevention","PREVENT")
        damage=self.add(session,"Generic Scalar Damage","DAMAGE")
        self.seal(session)
        self.cast(session,prevention,[observer.ref])
        self.finish(session)
        self.cast(session,damage,[observer.ref])
        self.finish(session)
        tokens=[card for card in session.state.cards.values() if card.is_token and card.zone=="battlefield" and card.owner=="A"]
        self.assertEqual(2,len(tokens))
        self.assertEqual(2,session.state.cards[observer.object_id].marked_damage)
        self.replay(session)

    def test_trusted_zone_event_object_then_live_current_characteristics_replay(self):
        session=self.session(24500004)
        self.register(session)
        observer=self.add(session,"Generic Scalar Entry Observer","ENTRY-OBSERVER",zone="battlefield")
        entrant=self.add(session,"Generic Scalar Self","ENTRANT")
        growth=self.add(session,"Generic Scalar Target","ENTRY-GROWTH")
        self.seal(session)
        before=session.state.players["A"].life
        self.cast(session,entrant,())
        for _ in range(20):
            if session.state.stack and session.state.stack[-1].kind=="triggered_ability":
                break
            session.engine.pump()
            principal=session.pending_principals()[0]
            self.assertTrue(session.act(principal,{"action_id":"pass"}).ok)
        self.assertEqual("battlefield",session.state.cards[entrant.object_id].zone)
        self.cast(session,growth,[entrant.ref])
        self.finish(session)
        self.assertEqual(before+5,session.state.players["A"].life)
        self.replay(session)

    def test_trusted_life_event_and_public_history_receiver_not_life_total(self):
        session=self.session(24500005)
        self.register(session)
        source=self.add(session,"Generic Scalar Source Life","GAIN-SOURCE",zone="battlefield")
        observer=self.add(session,"Generic Scalar Life Observer","LIFE-OBSERVER",zone="battlefield")
        history=self.add(session,"Generic Scalar History","HISTORY-SOURCE",zone="battlefield")
        self.seal(session)
        before={seat:player.life for seat,player in session.state.players.items()}
        self.activate(session,source)
        self.finish_with_targets(session,"B")
        self.assertEqual(before["A"]+2,session.state.players["A"].life)
        self.assertEqual(before["B"]-2,session.state.players["B"].life)
        self.activate(session,history,["C"])
        self.finish(session)
        self.assertEqual(before["C"]-2,session.state.players["C"].life)
        self.replay(session)

    def test_trusted_self_death_reads_departure_characteristics_and_replays(self):
        session=self.session(24500006)
        self.register(session)
        source=self.add(session,"Generic Scalar Death Draw","DEATH-DRAW",zone="battlefield")
        growth=self.add(session,"Generic Scalar Target","DEATH-GROWTH")
        destroy=self.add(session,"Generic Blink Destroy","DEATH-DESTROY")
        self.seal(session)
        self.cast(session,growth,[source.ref])
        self.finish(session)
        self.assertEqual(4,session.engine._numeric_stat(source.object_id,"power"))
        before=len(session.state.players["A"].zones["hand"])
        self.cast(session,destroy,[source.ref])
        self.finish(session)
        self.assertEqual("graveyard",session.state.cards[source.object_id].zone)
        self.assertEqual(before-1+4,len(session.state.players["A"].zones["hand"]))
        self.replay(session)


class EventPlayerSubjectActionTests(unittest.TestCase):
    """CR 608.2h object information differs from a locked occurrence player."""

    register_fixture_cards_on_add = True
    session = bound_actions.BoundEffectProgramRuntimeTests.session
    add = bound_actions.BoundEffectProgramRuntimeTests.add
    ready = bound_actions.BoundEffectProgramRuntimeTests.ready
    checkpoint = bound_actions.BoundEffectProgramRuntimeTests.checkpoint
    resolve = bound_actions.BoundEffectProgramRuntimeTests.resolve
    replay = bound_actions.BoundEffectProgramRuntimeTests.replay
    finish_combat = combat_actions.IndependentDualSourceEventRuntimeTests.finish_combat

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name).resolve() / 'event-player-subject.sqlite3'
        build_fixture_database([ROOT / 'tests/fixtures/bound-effect-program-cards.json',
                               ROOT / 'tests/fixtures/linked-exile-return-cards.json',
                               ROOT / 'tests/fixtures/event-player-subject-cards.json'], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Generic Event Subject Deck',
            [DeckEntry('Generic Bound Commander', 1, 'commander'), DeckEntry('Generic Bound Plains', 30)],
            ['Generic Bound Commander'])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def trusted_binding(self, session, card):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs import bind_card_program_runtime
        program = compile_best_available_card_program(self.db, self.db.lookup(card.printed_name),
            semantic_registry=session.engine.semantics, capability_registry=self.registry,
            capability_profile='commander_review')
        binding = bind_card_program_runtime(program, capability_registry=self.registry, profile='commander_review')
        self.assertTrue(binding['strict_capability_ready'], binding)
        self.assertEqual('capability_closed', binding['trust_basis'])
        return binding

    def until(self, session, predicate):
        for _ in range(80):
            session.engine.pump()
            if predicate(session):
                return
            decision = session.state.pending_decision
            self.assertIsNotNone(decision)
            if decision.kind == 'priority':
                response = {'action_id': 'pass'}
            elif decision.kind == 'combat.blockers':
                response = {'action_id': 'block', 'blocks': {}}
            elif decision.kind == 'trigger.order':
                response = {'action_id': 'order', 'triggers': [item.ref for item in session.state.pending_trigger_batches[0].items]}
            else:
                self.fail('Unexpected subject-control decision ' + decision.kind)
            result = session.act(session.pending_principals()[0], response)
            self.assertTrue(result.ok, result.summary)
        self.fail('Subject-control action did not reach the required state')

    def cast_at_priority(self, session, seat, card, targets):
        self.trusted_binding(session, card)
        for _ in range(8):
            session.engine.pump()
            self.assertEqual('priority', session.state.pending_decision.kind)
            if session.pending_principals()[0] == 'pilot:' + seat:
                break
            self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
        else:
            self.fail('The casting principal did not receive priority')
        actions = session.packet('pilot:' + seat, full=True)['decision']['ctx']['legal']['actions']
        action = next(value for value in actions if value['id'] == 'cast:' + card.ref)
        accepted = session.act('pilot:' + seat, {'action_id': action['id'], 'targets': list(targets), 'pay': 'auto'})
        self.assertTrue(accepted.ok, accepted.summary)

    def combat_draw(self, observer_name, expected, *, active='A', cast_observer=True, steal_observer=False):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs import bind_card_program_runtime
        import json

        session = self.session(393001)
        engine = session.engine
        observer = self.add(engine, observer_name, zone='hand' if cast_observer else 'battlefield', ref='subject-observer')
        attacker = self.add(engine, 'Generic Bound Body', seat=active, ref='subject-attacker')
        attacker.acquired_control_turn_count = -1
        if steal_observer:
            control = self.add(engine, 'Generic Event Subject Control', seat='D', zone='hand', ref='subject-control')
            self.add(engine, 'Generic Bound Plains', seat='D', ref='control-payment-land')
        if cast_observer:
            offered = self.ready(session, observer, {'U': 1})
        else:
            # A constructed public board isolates three distinct player roles.
            engine.state.active_player = active
            engine.state.started = True
            engine.state.phase = 'precombat_main'
            engine.state.step = 'main'
            engine._grant_priority(active)
            engine.pump()
        engine.state.phase_index = 3
        record = self.db.lookup(observer.printed_name)
        program = compile_best_available_card_program(self.db, record, semantic_registry=engine.semantics,
            capability_registry=self.registry, capability_profile='commander_review')
        binding = bind_card_program_runtime(program, capability_registry=self.registry, profile='commander_review')
        self.assertTrue(binding['strict_capability_ready'], binding)
        self.assertEqual('capability_closed', binding['trust_basis'])
        self.checkpoint(session)
        if cast_observer:
            self.assertTrue(session.act('pilot:A', {'action_id': offered['id'], 'pay': 'auto'}).ok)
            self.resolve(session)
        self.assertEqual('battlefield', engine.state.cards[observer.object_id].zone)
        for _ in range(64):
            engine.pump()
            decision = engine.state.pending_decision
            self.assertIsNotNone(decision)
            if decision.kind == 'combat.attackers':
                break
            self.assertEqual('priority', decision.kind)
            passed = session.act(session.pending_principals()[0], {'action_id': 'pass'})
            self.assertTrue(passed.ok, passed.summary)
        else:
            self.fail('Actual priority passes did not reach the attackers decision')
        hands = {seat: set(engine.state.players[seat].zones['hand']) for seat in 'ABCD'}
        before_life = engine.state.players['B'].life
        before_hash = authoritative_state_hash(session.state)
        denied = session.act('pilot:D', {'action_id': 'attack', 'attackers': {attacker.ref: 'B'}})
        self.assertFalse(denied.ok)
        self.assertEqual(before_hash, authoritative_state_hash(session.state))
        accepted = session.act('pilot:' + active, {'action_id': 'attack', 'attackers': {attacker.ref: 'B'}})
        self.assertTrue(accepted.ok, accepted.summary)
        if steal_observer:
            self.until(session, lambda current: any(item.source_object_id == observer.object_id
                and item.context.get('event') == 'damage.dealt' for item in current.state.stack))
            self.cast_at_priority(session, 'D', control, [observer.ref])
            self.until(session, lambda current: current.state.cards[observer.object_id].controller == 'D')
            pending = next(item for item in session.state.stack if item.source_object_id == observer.object_id)
            self.assertEqual('A', pending.controller)
            session = self.replay(session, load=True)
        session = self.finish_combat(session, pending_reload=not steal_observer)
        engine = session.engine
        self.assertEqual(before_life - int(self.db.lookup('Generic Bound Body').power), engine.state.players['B'].life)
        triggers = [event for event in engine.state.events
                    if event.code == 'stack.trigger' and event.details.get('source') == observer.ref]
        self.assertEqual(1, len(triggers))
        if steal_observer:
            self.assertEqual('D', engine.state.cards[observer.object_id].controller)
        for owner in 'ABCD':
            for object_id in set(engine.state.players[owner].zones['hand']) - hands[owner]:
                reference = engine.state.cards[object_id].ref
                for viewer in 'ABCD':
                    snapshot = session.projector._snapshot('pilot:' + viewer)
                    self.assertNotIn('authoritative_checkpoint', snapshot)
                    rendered = json.dumps(snapshot, sort_keys=True)
                    if owner == viewer:
                        self.assertIn(reference, rendered)
                    else:
                        self.assertNotIn(reference, rendered)
        self.replay(session, load=True)
        observed = {seat: len(engine.state.players[seat].zones['hand']) - len(hands[seat]) for seat in 'ABCD'}
        self.observation = {'strict_capability_ready': binding['strict_capability_ready'],
            'trust_basis': binding['trust_basis'], 'hand_deltas': observed,
            'damage': before_life - engine.state.players['B'].life, 'triggers': len(triggers),
            'pending_reload_and_pre_action_replay': True}
        self.assertEqual(expected, observed, self.observation)

    def test_damaged_player_draw_keeps_its_locked_recipient_in_actual_combat(self):
        self.combat_draw('Generic Event Damaged Player Observer', {'A': 0, 'B': 1, 'C': 0, 'D': 0})

    def test_you_draw_keeps_locked_trigger_controller_distinct_from_damaged_player(self):
        self.combat_draw('Generic Event Trigger Controller Observer', {'A': 1, 'B': 0, 'C': 0, 'D': 0})

    def test_you_draw_remains_with_locked_controller_after_actual_observer_control_change(self):
        self.combat_draw('Generic Event Trigger Controller Observer', {'A': 1, 'B': 0, 'C': 0, 'D': -1},
            steal_observer=True)

    def test_death_controller_uses_departure_lki_after_actual_control_and_reentry(self):
        session = self.session(393020)
        engine = session.engine
        observer = self.add(engine, 'Generic Event Death Controller Observer', zone='hand', ref='death-subject-observer')
        victim = self.add(engine, 'Generic Bound Body', ref='departing-creature')
        control = self.add(engine, 'Generic Event Subject Control', seat='D', zone='hand', ref='death-subject-control')
        self.add(engine, 'Generic Bound Plains', seat='D', ref='death-control-payment')
        destroy = self.add(engine, 'Generic Blink Destroy', zone='hand', ref='death-subject-destroy')
        return_card = self.add(engine, 'Generic Event Subject Return', zone='hand', ref='death-subject-return')
        action = self.ready(session, observer, {'U': 1, 'W': 2})
        engine.state.phase_index = 3
        self.trusted_binding(session, observer)
        self.checkpoint(session)
        self.assertTrue(session.act('pilot:A', {'action_id': action['id'], 'pay': 'auto'}).ok)
        self.resolve(session)
        self.cast_at_priority(session, 'D', control, [victim.ref])
        self.resolve(session)
        self.assertEqual('D', engine.state.cards[victim.object_id].controller)
        old_identity = engine.state.cards[victim.object_id].logical_object_id
        hands = {seat: len(engine.state.players[seat].zones['hand']) for seat in 'ABCD'}
        previous_d_hand = set(engine.state.players['D'].zones['hand'])
        self.cast_at_priority(session, 'A', destroy, [victim.ref])
        self.until(session, lambda current: any(item.source_object_id == observer.object_id
            and item.context.get('event') == 'creature.dies' for item in current.state.stack))
        pending = next(item for item in session.state.stack if item.source_object_id == observer.object_id)
        self.assertEqual('A', pending.controller)
        self.assertEqual('D', pending.context['previous_controller'])
        self.assertEqual(old_identity, pending.context['card_object_identity'])
        self.cast_at_priority(session, 'A', return_card, [victim.ref])
        self.until(session, lambda current: current.state.cards[victim.object_id].zone == 'battlefield')
        current = session.state.cards[victim.object_id]
        self.assertNotEqual(old_identity, current.logical_object_id)
        self.assertEqual('A', current.controller)
        pending = next(item for item in session.state.stack if item.source_object_id == observer.object_id)
        self.assertEqual(old_identity, pending.context['card_object_identity'])
        self.assertEqual('D', pending.context['previous_controller'])
        session = self.replay(session, load=True)
        pending = next(item for item in session.state.stack if item.source_object_id == observer.object_id)
        self.assertEqual(old_identity, pending.context['card_object_identity'])
        self.assertEqual('D', pending.context['previous_controller'])
        self.resolve(session)
        self.assertEqual(hands['D'] + 1, len(session.state.players['D'].zones['hand']))
        self.assertEqual(hands['A'] - 2, len(session.state.players['A'].zones['hand']))
        self.assertEqual(hands['B'], len(session.state.players['B'].zones['hand']))
        self.assertEqual(hands['C'], len(session.state.players['C'].zones['hand']))
        added = set(session.state.players['D'].zones['hand']) - previous_d_hand
        self.assertEqual(1, len(added))
        reference = session.state.cards[next(iter(added))].ref
        import json
        for viewer in 'ABCD':
            rendered = json.dumps(session.projector._snapshot('pilot:' + viewer), sort_keys=True)
            if viewer == 'D':
                self.assertIn(reference, rendered)
            else:
                self.assertNotIn(reference, rendered)
        self.replay(session, load=True)

    def test_unrepresented_creature_controller_subject_has_no_trusted_program(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs import bind_card_program_runtime

        for index, name in enumerate(('Generic Event Creature Controller Observer',
                                      'Generic Event Global Creature Controller Observer')):
            with self.subTest(name=name):
                session = self.session(393010 + index)
                engine = session.engine
                observer = self.add(engine, name, zone='hand', ref='unsupported-subject')
                program = compile_best_available_card_program(self.db, self.db.lookup(name),
                    semantic_registry=engine.semantics, capability_registry=self.registry,
                    capability_profile='commander_review')
                binding = bind_card_program_runtime(program, capability_registry=self.registry, profile='commander_review')
                self.assertFalse(binding['strict_capability_ready'])
                self.assertFalse(binding['compatible_ready'])
                self.assertTrue(program.residuals)
                self.assertFalse(any(engine.semantic_program_is_current_trusted(value)
                    for value in engine.semantics.programs_for_oracle(observer.oracle_id)))
                engine.state.active_player = 'A'
                engine.state.started = True
                engine.state.phase = 'precombat_main'
                engine.state.step = 'main'
                engine.state.phase_index = 3
                engine.state.players['A'].mana_pool['U'] = 1
                engine._grant_priority('A')
                engine.pump()
                self.checkpoint(session)
                for principal in ('pilot:D',):
                    before = authoritative_state_hash(session.state)
                    denied = session.act(principal, {'action_id': 'cast:' + observer.ref, 'pay': 'auto'})
                    self.assertFalse(denied.ok)
                    self.assertEqual(before, authoritative_state_hash(session.state))
                self.assertEqual('hand', engine.state.cards[observer.object_id].zone)
                self.replay(session, load=True)


if __name__ == "__main__":
    unittest.main()


class GraveyardTargetManaValueSpecTests(unittest.TestCase):
    def spec(self):
        return ScalarEffectAmountSpec(ScalarAmountOrigin.TARGET_GRAVEYARD_MANA_VALUE,
            characteristic='mana_value',schema_version=15)

    def test_new_quantity_is_immutable_exact_version15_and_round_trips_without_new_wire_fields(self):
        from dataclasses import FrozenInstanceError
        spec=self.spec();wire=spec.to_dict()
        self.assertEqual(spec,ScalarEffectAmountSpec.from_dict(wire))
        self.assertEqual({'kind','schema_version','origin','characteristic','history_fact','coefficient','binding_id'},set(wire))
        self.assertEqual((15,'target_graveyard_mana_value','mana_value',1),(wire['schema_version'],wire['origin'],wire['characteristic'],wire['coefficient']))
        with self.assertRaises(FrozenInstanceError):spec.coefficient=2

    def test_historical_scalar_versions_cannot_carry_new_graveyard_authority_and_new_version_cannot_relabel_old_target(self):
        wire=self.spec().to_dict()
        for version in range(1,15):
            with self.subTest(version=version),self.assertRaises(PublicQueryAmountError):
                ScalarEffectAmountSpec.from_dict({**wire,'schema_version':version})
        with self.assertRaises(PublicQueryAmountError):
            ScalarEffectAmountSpec.from_dict({**wire,'origin':ScalarAmountOrigin.TARGET.value})
        old=ScalarEffectAmountSpec(ScalarAmountOrigin.TARGET,characteristic='mana_value')
        self.assertEqual(old,ScalarEffectAmountSpec.from_dict(old.to_dict()))
        self.assertNotIn('quantity_expression.graveyard_target_mana_value',old.referenced_quantity_capabilities)

    def test_unrepresented_characteristic_scaling_binding_and_unknown_fields_fail_closed(self):
        wire=self.spec().to_dict()
        for change in ({'characteristic':'power'},{'characteristic':'toughness'},{'coefficient':2},
                {'coefficient':-1},{'coefficient':True},{'binding_id':'another-target'},{'history_fact':'cards_drawn'},
                {'schema_version':True},{'schema_version':16},{'target_group':'target_1'},{'unknown':None}):
            with self.subTest(change=change),self.assertRaises(PublicQueryAmountError):
                ScalarEffectAmountSpec.from_dict({**wire,**change})

    def test_raw_quantity_minimum_requires_fine_owner_without_a_coverage_annotation(self):
        from quorune.card_programs.descriptor_requirements import typed_result_amount_runtime_dependencies
        from quorune.scalar_effect_amount_model import GRAVEYARD_TARGET_MANA_VALUE_CAPABILITY
        from quorune.rules.capabilities import load_default_capability_registry
        required=typed_result_amount_runtime_dependencies(self.spec().to_dict())
        self.assertIn(GRAVEYARD_TARGET_MANA_VALUE_CAPABILITY,required)
        self.assertIn('quantity_expression.scalar_effect_amount',required)


class GraveyardTargetManaValueLifecycleTests(unittest.TestCase):
    def fixture(self):
        host,item,card,data,_=ScalarEffectAmountValueTests().host_and_item()
        card.zone='graveyard';card.zone_change_counter=0
        spec=ScalarEffectAmountSpec(ScalarAmountOrigin.TARGET_GRAVEYARD_MANA_VALUE,
            characteristic='mana_value',schema_version=15)
        effects=({'op':'gain_life','amount':spec.to_dict()},)
        host.semantics=SimpleNamespace(get=lambda key:SimpleNamespace(effects=effects))
        item.targets=[card.ref];item.context={'target_snapshots':{card.ref:{'zone_change_counter':0}}}
        return host,item,card,data,spec

    def test_current_public_mana_value_is_pinned_before_return_to_hidden_hand_and_never_reads_new_incarnation(self):
        host,item,card,data,spec=self.fixture()
        self.assertEqual(3,resolve_scalar_effect_amount(host,spec.to_dict(),item))
        data['mana_value']=7.0;pin_scalar_characteristic_departures(host,[card])
        card.zone='hand';card.logical_object_id='source:2';card.zone_change_counter=1;data['mana_value']=999.0
        with mock.patch.object(host,'_effective_card_data',side_effect=AssertionError('Read a hidden replacement incarnation')):
            self.assertEqual(7,resolve_scalar_effect_amount(host,spec.to_dict(),item))
        self.assertEqual('graveyard',item.context[SCALAR_REFERENCE_CONTEXT][spec.origin.value]['zone'])

    def test_departure_pin_captures_an_unread_target_and_survives_context_round_trip(self):
        import json
        host,item,card,data,spec=self.fixture();data['mana_value']=0.0
        pin_scalar_characteristic_departures(host,[card]);card.zone='hand';card.logical_object_id='source:2'
        item.context=json.loads(json.dumps(item.context))
        with mock.patch.object(host,'_effective_card_data',side_effect=AssertionError('Hidden information was reread')):
            self.assertEqual(0,resolve_scalar_effect_amount(host,spec.to_dict(),item))

    def test_mana_value_read_does_not_require_unrelated_power_toughness_or_type_information(self):
        host,item,card,data,spec=self.fixture();data['power']='*';data['toughness']='*'
        with mock.patch.object(host,'_type_parts',side_effect=AssertionError('Unrelated characteristic requested')):
            self.assertEqual(3,resolve_scalar_effect_amount(host,spec.to_dict(),item))
            pin_scalar_characteristic_departures(host,[card])
        saved=item.context[SCALAR_REFERENCE_CONTEXT][spec.origin.value]
        self.assertIsNone(saved['power']);self.assertIsNone(saved['toughness'])

    def test_unrelated_graveyard_departures_do_not_evaluate_or_cache_the_target(self):
        host,item,card,data,spec=self.fixture();other=SimpleNamespace(object_id='other',logical_object_id='other:1',zone='graveyard')
        before=deepcopy(item.context)
        with mock.patch.object(host,'_effective_card_data') as read:
            pin_scalar_characteristic_departures(host,[other])
        read.assert_not_called();self.assertEqual(before,item.context)

    def test_changed_target_incarnation_or_non_graveyard_origin_rejects_before_reading_characteristics(self):
        for mode in ('reentered','hand','exile','no-target','two-targets'):
            with self.subTest(mode=mode):
                host,item,card,data,spec=self.fixture()
                if mode=='reentered':card.zone_change_counter=1;card.logical_object_id='source:2'
                elif mode in ('hand','exile'):card.zone=mode
                elif mode=='no-target':item.targets=[]
                else:item.targets=[card.ref,card.ref]
                with mock.patch.object(host,'_effective_card_data') as read,self.assertRaises(PublicQueryAmountError):
                    resolve_scalar_effect_amount(host,spec.to_dict(),item)
                read.assert_not_called()

    def test_forged_snapshot_scope_or_reference_and_unavailable_intrinsic_values_fail_closed(self):
        for field,value in (('zone','hand'),('ref','another-target')):
            with self.subTest(field=field):
                host,item,card,data,spec=self.fixture();pin_scalar_characteristic_departures(host,[card])
                item.context[SCALAR_REFERENCE_CONTEXT][spec.origin.value][field]=value
                with self.assertRaises(PublicQueryAmountError):resolve_scalar_effect_amount(host,spec.to_dict(),item)
        for value in (None,True,-1,1.5,'3'):
            with self.subTest(value=value):
                host,item,card,data,spec=self.fixture();data['mana_value']=value
                with self.assertRaises(PublicQueryAmountError):resolve_scalar_effect_amount(host,spec.to_dict(),item)

    def test_fresh_missing_graveyard_departure_pin_mutant_is_killed_by_public_to_hidden_witness(self):
        witness=GraveyardTargetManaValueLifecycleTests('test_current_public_mana_value_is_pinned_before_return_to_hidden_hand_and_never_reads_new_incarnation')
        witness.test_current_public_mana_value_is_pinned_before_return_to_hidden_hand_and_never_reads_new_incarnation()
        with mock.patch(__name__+'.pin_scalar_characteristic_departures',return_value=None),self.assertRaises(AssertionError):
            witness.test_current_public_mana_value_is_pinned_before_return_to_hidden_hand_and_never_reads_new_incarnation()


class GraveyardTargetManaValueCompilerTests(unittest.TestCase):
    def test_complete_return_then_life_reuses_original_target_query_and_order_without_accepting_new_riders(self):
        from quorune.compiler.return_to_hand_templates import targeted_own_graveyard_return_to_hand_effect_template as parse
        text="Return target card from your graveyard to your hand. You gain life equal to that card's mana value."
        template=parse(text);self.assertIsNotNone(template)
        _name,effects,schema,mechanics=template.compiled()
        self.assertEqual(['return_graveyard_card_to_owner_hand','life'],[e['op'] for e in effects])
        self.assertEqual(['graveyard'],schema['zones']);self.assertEqual(15,effects[1]['delta']['schema_version'])
        self.assertEqual('$controller',effects[1]['player'])
        for wrong in (text+' Draw a card.',text.replace('your graveyard','a graveyard'),
                text.replace('target card','up to one target card'),text.replace('mana value','power'),
                text.replace('You gain','Target player gains')):
            with self.subTest(wrong=wrong):self.assertIsNone(parse(wrong))

    def test_default_compiler_keeps_complete_span_and_quantity_requires_fine_owner(self):
        from dataclasses import replace
        from test_qualified_zone_event_queries import query_record
        text="Return target card from your graveyard to your hand. You gain life equal to that card's mana value."
        record=replace(query_record(text),type_line='Sorcery',power=None,toughness=None)
        ir=compile_oracle_card(record,capability_registry=load_default_capability_registry(),capability_profile='commander_review')
        node,=ir.faces[0].nodes
        self.assertTrue(node.lowerable);self.assertEqual(text,node.text)
        self.assertEqual(15,node.effects[1]['delta']['schema_version'])
        self.assertIn('quantity_expression.graveyard_target_mana_value',node.capability_dependencies)
        self.assertIn('card.return.own_graveyard_to_owner_hand',node.capability_dependencies)
        self.assertIn('target.revalidate_resolution',node.capability_dependencies)
        self.assertIn('cr-119-life',node.mechanics)

    def test_new_quantity_cannot_escape_the_closed_life_result_slot(self):
        from quorune.compiler.scalar_effect_amounts import scalar_amount_shape_context
        from quorune.scalar_effect_amount_model import SCALAR_AMOUNT_MECHANIC
        spec=GraveyardTargetManaValueSpecTests().spec()
        effect={'op':'draw','player':'$controller','count':spec.to_dict()}
        self.assertIsNone(scalar_amount_shape_context((effect,),{SCALAR_AMOUNT_MECHANIC}))


class CommittedCastSpellColorCounterTests(InheritedNativeFixture, unittest.TestCase):
    TEXT = "Whenever you cast a spell, put one charge counter on this creature for each of that spell's colors."

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        directory = Path(cls.temporary.name)
        definitions = (
            ("Brine Steward", "Legendary Creature — Scout", "", []),
            ("Silt Haven", "Basic Land — Plains", "", []),
            ("Strata Collector", "Creature — Scout", cls.TEXT, []),
            ("Prismatic Echo", "Instant", "You gain 2 life.", ["U", "R", "G"]),
            ("Glass Note", "Instant", "You gain 1 life.", []),
            ("Shelter the Stack", "Instant", "Counter target spell.", []),
        )
        cards = []
        for index, (name, type_line, text, colors) in enumerate(definitions, 1):
            row = {
                "oracle_id": f"00000000-0000-4000-8000-0000003506{index:02}",
                "name": name, "type_line": type_line, "oracle_text": text, "keywords": [],
                "mana_cost": "{0}", "cmc": 0, "colors": colors, "legalities": {"commander": "legal"},
            }
            if "Creature" in type_line:
                row.update(power="2", toughness="4")
            cards.append(row)
        fixture = directory / "cast-colors.json"
        fixture.write_text(json.dumps({"schema_version": 1, "cards": cards}), encoding="utf-8")
        database = directory / "cast-colors.sqlite3"
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Strata probes", [DeckEntry("Brine Steward", 1, "commander"), DeckEntry("Silt Haven", 30)],
            ["Brine Steward"],
        )

    def test_committed_cast_color_counter_rejects_wrong_occurrence_and_dependency(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.cast_event_amounts import (
            CAST_COLOR_COUNT_CAPABILITY, cast_color_count_runtime_dependencies, committed_cast_spell_color_count,
        )

        game = self.session(350601)
        observer = self.add(game.engine, "Strata Collector")
        self.assert_closed(game, observer)
        program, = game.engine.semantics.programs_for_oracle(observer.oracle_id)
        self.assertIn(CAST_COLOR_COUNT_CAPABILITY, cast_color_count_runtime_dependencies(program))
        remaining = tuple(cap for cap in program.capability_dependencies if cap != CAST_COLOR_COUNT_CAPABILITY)
        changed = replace(program, capability_dependencies=remaining,
                          capability_closure=self.registry.closure(remaining, profile="commander_review").to_dict())
        reports = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
        self.assertIn(f"capability:undeclared_runtime_dependency:{CAST_COLOR_COUNT_CAPABILITY}", reports["blockers"])
        with self.assertRaises(ValueError):
            cast_color_count_runtime_dependencies(replace(program, event_condition=None))
        original = {
            "event": "spell.cast", "schema_version": 7, "card": "Q", "object_id": "q", "logical_object_id": "q@2",
            "stack": "S1", "player": "A", "controller": "A", "to": "stack", "colors": ["U", "G"],
        }
        sample = SimpleNamespace(kind="triggered_ability", controller="A", context=original)
        self.assertEqual(2, committed_cast_spell_color_count(sample))
        with self.assertRaises(PublicQueryAmountError):
            committed_cast_spell_color_count(SimpleNamespace(
                kind="triggered_ability", controller="B", context=original,
            ))
        self.assertEqual(2, committed_cast_spell_color_count(SimpleNamespace(
            kind="triggered_ability", controller="B", context={**original, "copied_from_stack": "S2"},
        )))
        for change in ({"event": "spell.copy"}, {"schema_version": 1}, {"colors": None},
                       {"colors": ["G", "G"]}, {"colors": ["G", "U"]}, {"logical_object_id": ""}):
            with self.subTest(change=change), self.assertRaises(PublicQueryAmountError):
                committed_cast_spell_color_count(SimpleNamespace(
                    kind="triggered_ability", controller="A", context={**original, **change},
                ))

    def _arranged_scene(self, seed):
        session = self.session(seed)
        observer = self.add(session.engine, "Strata Collector")
        multicolor = self.add(session.engine, "Prismatic Echo", zone="hand", ref="private-owned-cast")
        foreign = self.add(session.engine, "Prismatic Echo", seat="B", zone="hand")
        colorless = self.add(session.engine, "Glass Note", zone="hand")
        response = self.add(session.engine, "Shelter the Stack", seat="B", zone="hand")
        self.assert_closed(session, observer)
        self.prepare(session)
        self.checkpoint(session)
        return session, observer, multicolor, foreign, colorless, response

    def test_committed_cast_color_counter_uses_sealed_effective_not_paid_colors_in_replay(self):
        from quorune.semantic_runtime.intents import CopyStackItemIntent
        from quorune.semantic_runtime.stack_execution import execute_stack_copy

        game, observer, spell, foreign, colorless, response = self._arranged_scene(350602)
        self.cast(game, "B", foreign)
        self.assertEqual(0, self.trigger_count(game, observer))
        self.assertIsNone(self.resolve(game))
        self.cast(game, "A", colorless)
        self.assertEqual(1, self.trigger_count(game, observer))
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.cards[observer.object_id].counters)
        self.cast(game, "A", spell)
        original, = (item for item in game.state.stack if item.card_object_id == spell.object_id)
        trigger, = (item for item in game.state.stack if item.kind == "triggered_ability")
        self.assertEqual(("U", "R", "G"), tuple(trigger.context["colors"]))
        self.assertEqual(0, trigger.context["mana_spent_total"])
        from quorune.cast_event_amounts import committed_cast_spell_color_count
        self.assertEqual(3, committed_cast_spell_color_count(trigger))
        self.assertEqual(original.ref, trigger.context["stack"])
        game = self.replay(game, load=True)
        copied_ref = execute_stack_copy(game.engine, CopyStackItemIntent(
            actor="A", controller="A", target_stack_ref=original.ref,
            targets=(), target_groups={}, reason="Prepared copy-only occurrence",
        ))
        self.assertIsNotNone(copied_ref)
        self.assertEqual(1, self.trigger_count(game, observer))
        self.checkpoint(game)
        self.cast(game, "B", response, [original.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertEqual({"charge": 3}, game.state.cards[observer.object_id].counters)
        self.replay(game, load=True)

    def test_committed_cast_color_counter_fixed_and_paid_mana_substitution_mutant_is_killed(self):
        game, observer, spell, _, _, _ = self._arranged_scene(350603)
        self.cast(game, "A", spell)
        with mock.patch("quorune.cast_event_amounts.committed_cast_spell_color_count", return_value=0):
            self.assertIsNone(self.resolve(game))
        self.assertNotEqual({"charge": 3}, game.state.cards[observer.object_id].counters)
        self.assertFalse(game.state.cards[observer.object_id].counters)
