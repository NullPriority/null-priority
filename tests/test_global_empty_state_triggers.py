"""CR603.8: versioned global state subscriptions and own-cast payment."""
from quorune.rules.capabilities import read_capability_registry_document
from copy import deepcopy
from dataclasses import replace
import unittest
from types import SimpleNamespace
from quorune.state_trigger_model import PublicStateTriggerSpec
from quorune.compiler.state_trigger_nodes import _state_condition
from quorune.characteristic_fragments import CharacteristicQuantityScope
from quorune.object_predicate import ObjectQuerySpec
from inherited_composition_fixture import InheritedNativeFixture
import scenario_protocol_fixture as scenario
import test_target_recipient_results as recipients
from quorune.cast_source_sacrifice_payment import CastSourceSacrificePaymentSpec,cast_source_sacrifice_spec,cast_source_sacrifice_runtime_dependencies
from native_database_fixture import native_database_teardown

class GlobalEmptyStateModelTests(unittest.TestCase):
    def test_global_codec_two_preserves_legacy_one_and_its_rejection_boundary(self):
        condition=_state_condition('there are no lands on the battlefield','Boundary')
        spec=PublicStateTriggerSpec(condition,schema_version=2)
        self.assertEqual(spec,PublicStateTriggerSpec.from_condition(spec.event_condition()))
        self.assertEqual(2,spec.to_dict()['schema_version'])
        with self.assertRaises(ValueError):PublicStateTriggerSpec(condition)
        old=_state_condition('you control no creatures','Boundary')
        self.assertEqual(1,PublicStateTriggerSpec(old).to_dict()['schema_version'])
        with self.assertRaises(ValueError):PublicStateTriggerSpec(old,schema_version=2)

    def test_no_other_controlled_condition_sets_exclude_source_for_lone_revenant_and_dust_stalker(self):
        from quorune.compiler.public_state_queries import fixed_public_state_condition
        from quorune.continuous_conditions import FixedPublicStateConditionKind

        lone = fixed_public_state_condition('you control no other creatures', source_name='Lone Revenant')
        self.assertIsNotNone(lone)
        self.assertIs(FixedPublicStateConditionKind.QUERY_COUNT_AT_MOST, lone.kind)
        self.assertEqual(0, lone.amount)
        self.assertTrue(lone.quantity.exclude_source)
        self.assertEqual(('creature',), lone.quantity.query.types_all)

        stalker = fixed_public_state_condition('you control no other colorless creatures', source_name='Dust Stalker')
        self.assertIsNotNone(stalker)
        self.assertIs(FixedPublicStateConditionKind.QUERY_COUNT_AT_MOST, stalker.kind)
        self.assertEqual(0, stalker.amount)
        self.assertTrue(stalker.quantity.exclude_source)
        self.assertTrue(stalker.quantity.query.colorless)

        plain = fixed_public_state_condition('you control no creatures', source_name='Lone Revenant')
        self.assertIsNotNone(plain)
        self.assertFalse(plain.quantity.exclude_source)

    def test_global_query_rejects_changed_zone_owner_count_and_source_exclusion(self):
        condition=_state_condition('there are no lands on the battlefield','Boundary')
        mutations=[lambda:replace(condition,amount=1),lambda:replace(condition,quantity=replace(condition.quantity,exclude_source=True)),
            lambda:replace(condition,quantity=replace(condition.quantity,scope=CharacteristicQuantityScope.CONTROLLER_ZONE)),
            lambda:replace(condition,quantity=replace(condition.quantity,query=ObjectQuerySpec(zones=('battlefield',),types_all=('land',),owner='$controller')))]
        for mutate in mutations:
            with self.assertRaises(ValueError):PublicStateTriggerSpec(mutate(),schema_version=2)

    def test_cast_payment_is_explicit_wrapper_six_with_sealed_original_and_unchanged_cost_codec(self):
        spec=CastSourceSacrificePaymentSpec('land');effect=spec.effect()
        self.assertEqual(spec,cast_source_sacrifice_spec(effect));self.assertEqual(6,effect['schema_version'])
        self.assertEqual(2,effect['payment']['schema_version'])
        for changes in ({'schema_version':True},{'schema_version':2},{'player':'B'},{'source_stack':'other'},
                {'effects':[{'op':'draw','player':'$controller','count':1}]},
                {'declined_effects':[{'op':'counter_stack_target','stack':'other'}]}):
            with self.assertRaises(ValueError):cast_source_sacrifice_spec({**effect,**changes})

    def test_payload_keeps_payment_and_cast_authority_without_annotations(self):
        effect=CastSourceSacrificePaymentSpec('land').effect()
        base=dict(event='spell.cast',active_zone='stack',target_schema=None,event_condition={'field':'card','op':'eq','value':'$source.ref'})
        self.assertIn('choice.payment.cast_source_sacrifice',cast_source_sacrifice_runtime_dependencies(SimpleNamespace(**base),effect))
        for changes in ({'event':'resolve'},{'active_zone':'battlefield'},{'event_condition':None}):
            with self.assertRaises(ValueError):cast_source_sacrifice_runtime_dependencies(SimpleNamespace(**{**base,**changes}),effect)

    def test_global_subscription_uses_existing_pending_source_incarnation_suppression(self):
        from quorune.rules.state_triggers import state_trigger_available
        from quorune.state_trigger_model import STATE_TRIGGER_EVENT,STATE_TRIGGER_IDENTITY
        from quorune.semantics import SemanticProgram
        from quorune.source_maintenance import SourceMaintenanceSpec
        from quorune.model import StackItem
        spec=PublicStateTriggerSpec(_state_condition('there are no lands on the battlefield','Boundary'),schema_version=2)
        program=SemanticProgram(key='global-state',label='Global state',ability_id='trigger:front:n1',active_zone='battlefield',event=STATE_TRIGGER_EVENT,event_condition=spec.event_condition(),effects=[SourceMaintenanceSpec().effect()])
        source=SimpleNamespace(zone='battlefield',phased_out=False,object_id='source',logical_object_id='source@1')
        host=SimpleNamespace(state=SimpleNamespace(stack=[],pending_trigger_batches=[]),_fixed_public_state_condition_holds=lambda *_:True)
        self.assertTrue(state_trigger_available(host,source,program))
        item=StackItem('id:S1','S1','triggered_ability','A','State',source_object_id='source',semantic_key=program.key,context={STATE_TRIGGER_IDENTITY:'source@1'})
        host.state.stack.append(item);self.assertFalse(state_trigger_available(host,source,program))
        source.logical_object_id='source@2';self.assertTrue(state_trigger_available(host,source,program))


    def test_original_counter_reference_validation_omission_is_killed(self):
        from unittest.mock import patch
        import quorune.cast_source_sacrifice_payment as payment
        effect=payment.CastSourceSacrificePaymentSpec('land').effect()
        effect['declined_effects']=[{'op':'counter_stack_target','stack':'different'}]
        program=SimpleNamespace(event='spell.cast',active_zone='stack',target_schema=None,event_condition={'field':'card','op':'eq','value':'$source.ref'})
        def witness():
            with self.assertRaises(ValueError):payment.cast_source_sacrifice_runtime_dependencies(program,effect)
        witness()
        with patch.object(payment,'cast_source_sacrifice_spec',return_value=payment.CastSourceSacrificePaymentSpec('land')),self.assertRaises(AssertionError):witness()

class GlobalEmptyStateCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tempfile
        from pathlib import Path
        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'global-empty-state-compiler.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/global-empty-state-trigger-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
    tearDownClass = native_database_teardown()

    def test_actual_original_closes_all_three_material_abilities_with_data_derived_minima(self):
        from quorune.oracle_ir import compile_oracle_card,register_generated_programs
        from quorune.semantics import SemanticRegistry
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime,bind_semantic_program_runtime
        card=self.db.lookup('Mana Vortex',fuzzy=False)
        ir=compile_oracle_card(card,capability_registry=self.registry,capability_profile='commander_review')
        self.assertEqual('exact',ir.status,ir.material_residuals);self.assertEqual(3,len(ir.faces[0].nodes))
        semantics=SemanticRegistry();register_generated_programs(self.db,semantics,[card],trust_level='provisional',capability_registry=self.registry,capability_profile='commander_review',promote_exact_runtime_handlers=True,promote_exact_trigger_programs=True,promote_exact_effect_programs=True,promote_exact_capability_declarations=True)
        program=compile_best_available_card_program(self.db,card,semantic_registry=semantics,capability_registry=self.registry,capability_profile='commander_review')
        bound=bind_card_program_runtime(program,capability_registry=self.registry,profile='commander_review');self.assertTrue(bound['strict_capability_ready'],bound['blockers'])
        for event,cap in (('spell.cast','choice.payment.cast_source_sacrifice'),('state.condition','trigger.state.fixed_public_condition')):
            trigger=next(p for p in semantics.programs_for_oracle(card.oracle_id) if p.event==event)
            deps=tuple(c for c in trigger.capability_dependencies if c!=cap)
            altered=replace(trigger,coverage=(),handlers=(),capability_dependencies=deps,capability_closure=self.registry.closure(deps,profile='commander_review').to_dict())
            result=bind_semantic_program_runtime(altered,capability_registry=self.registry,profile='commander_review')
            self.assertFalse(result['strict']);self.assertTrue(any(cap in b for b in result['blockers']),result['blockers'])

    def test_genuine_payment_or_state_owner_withdrawal_rejects_original_and_preserves_controls(self):
        import json
        from common import ROOT
        from quorune.oracle_ir import compile_oracle_card
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        declarations=read_evidence_document(ROOT/'platform/capability-evidence-declarations.json');known=set(discover_tests(ROOT).values())
        for cap in ('choice.payment.cast_source_sacrifice','trigger.state.fixed_public_condition'):
            changed=deepcopy(raw);next(r for r in changed['capabilities'] if r['id']==cap).update(status='blocked',blockers=['global state/cast-payment owner withdrawn'])
            registry = build_verified_capability_registry(changed, declaration_source=declarations, discovered_test_ids=known)
            self.assertNotEqual('exact',compile_oracle_card(self.db.lookup('Mana Vortex'),capability_registry=registry,capability_profile='commander_review').status)
            for name in ('Memnite','Counterspell'):
                self.assertEqual('exact',compile_oracle_card(self.db.lookup(name),capability_registry=registry,capability_profile='commander_review').status)

class GlobalEmptyStateNativeTests(InheritedNativeFixture,unittest.TestCase):
    reject=recipients.TargetRecipientNativeTests.reject
    finish=recipients.TargetRecipientNativeTests.finish
    @classmethod
    def setUpClass(cls):
        import tempfile
        from pathlib import Path
        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition,DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'global-empty-state.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/global-empty-state-trigger-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Global empty-land state',[DeckEntry('Sliver Hivelord',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Sliver Hivelord'])

    def start_cast(self,s,source):
        self.assert_closed(s,source);self.cast_for(s,'A',source)
        original=next(i.ref for i in s.state.stack if i.kind=='spell' and i.card_object_id==source.object_id)
        decision=self.resolve(s);self.assertEqual('semantic.choice',decision.kind)
        self.assertEqual(['A'],decision.actors);return original

    def payment(self,s,cards):
        command={'action_id':'choose','cards':[card.ref for card in cards]};self.reject(s,'B',command)
        result=s.act('pilot:A',command);self.assertTrue(result.ok,result.summary)

    def state_refs(self,s,source):
        return [i.ref for i in s.state.stack if i.source_object_id==source.object_id and i.context.get('event')=='state.condition']

    def test_actual_cast_payment_sacrifices_only_one_land_or_counters_original(self):
        for pay in (False,True):
            with self.subTest(pay=pay):
                s=self.session(6038100+pay);source=self.add(s.engine,'Mana Vortex',zone='hand')
                lands=[self.add(s.engine,'Island',ref='vortex-cast-island-'+str(i)) for i in range(3)]
                wrong=self.add(s.engine,'Memnite');private=self.add(s.engine,'Counterspell',seat='C',zone='hand',ref='vortex-cast-private')
                self.prepare(s);self.checkpoint(s);self.start_cast(s,source)
                self.reject(s,'A',{'action_id':'choose','cards':[wrong.ref]})
                self.reject(s,'A',{'action_id':'choose','cards':[lands[0].ref,lands[1].ref]})
                self.payment(s,[lands[0]] if pay else []);self.assertIsNone(self.resolve(s))
                self.assertEqual('battlefield' if pay else 'graveyard',s.state.cards[source.object_id].zone)
                self.assertEqual('graveyard' if pay else 'battlefield',s.state.cards[lands[0].object_id].zone)
                self.assertEqual('battlefield',s.state.cards[wrong.object_id].zone);self.finish(s,private)

    def empty_world(self,seed):
        s=self.session(seed);source=self.add(s.engine,'Mana Vortex',zone='hand');land=self.add(s.engine,'Island')
        private=self.add(s.engine,'Counterspell',seat='C',zone='hand',ref='vortex-state-private')
        self.prepare(s,mana={'U':1,'C':1});self.checkpoint(s);original=self.start_cast(s,source);self.payment(s,[land])
        self.until(s,lambda ss:not any(i.ref==original for i in ss.state.stack) and ss.state.cards[source.object_id].zone=='battlefield')
        self.assertEqual(1,len(self.state_refs(s,source)));return s,source,private

    def test_actual_zero_land_state_queues_once_then_sacrifices_source(self):
        s,source,private=self.empty_world(6038110);ref=self.state_refs(s,source)[0]
        for _ in range(2):
            result=s.act(s.pending_principals()[0],{'action_id':'pass'});self.assertTrue(result.ok,result.summary)
            self.assertEqual([ref],self.state_refs(s,source))
        self.assertIsNone(self.resolve(s));self.assertEqual('graveyard',s.state.cards[source.object_id].zone);self.finish(s,private)

    def test_actual_countered_state_occurrence_retriggers_without_duplicate_pending_instance(self):
        s=self.session(6038120);source=self.add(s.engine,'Mana Vortex',zone='hand');land=self.add(s.engine,'Island')
        counter=self.add(s.engine,'Stifle',seat='B',zone='hand');private=self.add(s.engine,'Counterspell',seat='C',zone='hand',ref='vortex-retrigger-private')
        self.prepare(s,mana={'U':1,'C':1});s.state.players['B'].mana_pool['U']=1;self.checkpoint(s)
        original=self.start_cast(s,source);self.payment(s,[land]);self.until(s,lambda ss:not any(i.ref==original for i in ss.state.stack) and ss.state.cards[source.object_id].zone=='battlefield')
        old=self.state_refs(s,source)[0];self.cast_for(s,'B',counter,[old]);self.resolve_top(s)
        refs=self.state_refs(s,source);self.assertEqual(1,len(refs));self.assertNotEqual(old,refs[0])
        self.assertIsNone(self.resolve(s));self.assertEqual('graveyard',s.state.cards[source.object_id].zone);self.finish(s,private)

    def test_actual_late_land_does_not_recheck_already_triggered_state_condition(self):
        s=self.session(6038130);source=self.add(s.engine,'Mana Vortex',zone='hand');land=self.add(s.engine,'Island')
        atlas=self.add(s.engine,'Walking Atlas',seat='B');self.add(s.engine,'Fervor',seat='B');arriving=self.add(s.engine,'Forest',seat='B',zone='hand')
        private=self.add(s.engine,'Counterspell',seat='C',zone='hand',ref='vortex-late-land-private')
        self.assert_closed(s,atlas);self.prepare(s,mana={'U':1,'C':1});self.checkpoint(s)
        original=self.start_cast(s,source);self.payment(s,[land]);self.until(s,lambda ss:not any(i.ref==original for i in ss.state.stack) and ss.state.cards[source.object_id].zone=='battlefield')
        old=self.state_refs(s,source)[0];self.priority(s,'B')
        action=next(a for a in s.packet('pilot:B',full=True)['decision']['ctx']['legal']['actions'] if a['id']=='activate:'+atlas.ref+':ab1')
        result=s.act('pilot:B',{'action_id':action['id'],'pay':'auto'});self.assertTrue(result.ok,result.summary)
        self.assertEqual('semantic.choice',self.resolve(s).kind);command={'action_id':'choose','card':arriving.ref};self.reject(s,'A',command)
        result=s.act('pilot:B',command);self.assertTrue(result.ok,result.summary)
        self.until(s,lambda ss:ss.state.cards[arriving.object_id].zone=='battlefield');self.assertIn(old,self.state_refs(s,source))
        self.assertIsNone(self.resolve(s));self.assertEqual('graveyard',s.state.cards[source.object_id].zone)
        self.assertEqual('battlefield',s.state.cards[arriving.object_id].zone);self.finish(s,private)

    def test_actual_cast_trigger_survives_original_countered_then_declines_without_extra_sacrifice(self):
        s=self.session(6038140);source=self.add(s.engine,'Mana Vortex',zone='hand')
        lands=[self.add(s.engine,'Island',ref='vortex-gone-island-'+str(i)) for i in range(3)]
        counter=self.add(s.engine,'Counterspell',seat='B',zone='hand',ref='vortex-opponent-counter')
        private=self.add(s.engine,'Counterspell',seat='C',zone='hand',ref='vortex-original-gone-private')
        self.prepare(s);s.state.players['B'].mana_pool['U']=2;self.checkpoint(s);self.assert_closed(s,source);self.cast_for(s,'A',source)
        original=next(i.ref for i in s.state.stack if i.kind=='spell' and i.card_object_id==source.object_id)
        self.cast_for(s,'B',counter,[original]);self.resolve_top(s);self.assertEqual('graveyard',s.state.cards[source.object_id].zone)
        self.assertEqual('semantic.choice',self.resolve(s).kind);self.payment(s,[]);self.assertIsNone(self.resolve(s))
        self.assertEqual(['battlefield']*3,[s.state.cards[c.object_id].zone for c in lands]);self.finish(s,private)

    def test_actual_selected_payment_fault_rolls_back_land_stack_priority_and_retries(self):
        from unittest.mock import patch
        from quorune.semantic_choices.intent_host import SemanticChoiceIntentHostMixin
        from quorune.errors import GameRuleError
        from quorune.record import authoritative_state_hash
        s=self.session(6038150);source=self.add(s.engine,'Mana Vortex',zone='hand')
        lands=[self.add(s.engine,'Island',ref='vortex-fault-island-'+str(i)) for i in range(3)]
        private=self.add(s.engine,'Counterspell',seat='C',zone='hand',ref='vortex-fault-private')
        self.prepare(s);self.checkpoint(s);self.start_cast(s,source);original=SemanticChoiceIntentHostMixin.move_objects_simultaneously_intent;calls=[]
        def fault(host,intent):
            result=original(host,intent);calls.append(True);raise GameRuleError('cast payment rollback witness')
        command={'action_id':'choose','cards':[lands[0].ref]};before=authoritative_state_hash(s.state)
        with patch.object(SemanticChoiceIntentHostMixin,'move_objects_simultaneously_intent',fault):
            result=s.act('pilot:A',command);self.assertFalse(result.ok);self.assertEqual(before,authoritative_state_hash(s.state))
        self.assertTrue(calls);self.assertEqual('battlefield',s.state.cards[lands[0].object_id].zone)
        self.assertTrue(s.act('pilot:A',command).ok);self.assertIsNone(self.resolve(s));self.assertEqual('battlefield',s.state.cards[source.object_id].zone);self.finish(s,private)

    def test_fresh_counter_consequence_omission_is_killed_by_actual_decline(self):
        from unittest.mock import patch
        from quorune.semantic_runtime.stack_counter_handlers import CounterStackTargetHandler
        from quorune.semantic_runtime.intents import IntentPlan
        with patch.object(CounterStackTargetHandler,'lower',return_value=IntentPlan(operation='counter_stack_target',handler_id='generic.counter-stack-target.v1',intents=(),result_shape='by_player')):
            result=unittest.TestResult();type(self)('test_actual_cast_payment_sacrifices_only_one_land_or_counters_original').run(result)
            self.assertFalse(result.errors,result.errors);self.assertTrue(result.failures,'Declining paid no cost and failed to counter the original without detection')

    def test_actual_opponent_last_land_prevents_state_until_its_upkeep_sacrifice(self):
        s=self.session(6038160);source=self.add(s.engine,'Mana Vortex',zone='hand');own=self.add(s.engine,'Island')
        foreign=self.add(s.engine,'Island',seat='B',ref='vortex-opponent-last-land')
        private=self.add(s.engine,'Counterspell',seat='C',zone='hand',ref='vortex-upkeep-private')
        self.prepare(s,mana={'U':1,'C':1});self.checkpoint(s);self.start_cast(s,source);self.payment(s,[own])
        self.assertIsNone(self.resolve(s));self.assertEqual('battlefield',s.state.cards[source.object_id].zone)
        self.assertEqual([],self.state_refs(s,source));self.assertEqual('battlefield',s.state.cards[foreign.object_id].zone)
        self.until(s,lambda ss:ss.state.active_player=='B' and ss.state.phase=='beginning' and ss.state.step=='upkeep')
        decision=self.resolve(s);self.assertEqual('choice.apnap',decision.kind);self.assertEqual(['B'],decision.actors)
        command={'action_id':'choose','cards':[foreign.ref]};self.reject(s,'A',command)
        result=s.act('pilot:B',command);self.assertTrue(result.ok,result.summary)
        self.assertIsNone(self.resolve(s));self.assertEqual('graveyard',s.state.cards[foreign.object_id].zone)
        self.assertEqual('graveyard',s.state.cards[source.object_id].zone);self.finish(s,private)


_SUBTYPE_ABSENCE_FIXTURE = {
    "schema_version": 1,
    "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
    "cards": [
        {
            "oracle_id": "42e041c0-ffbc-4bf8-a5aa-f0d14aad7112",
            "name": "Spirit Mirror",
            "mana_cost": "{2}{W}{W}",
            "type_line": "Enchantment",
            "oracle_text": (
                "At the beginning of your upkeep, if there are no Reflection tokens on the battlefield, "
                "create a 2/2 white Reflection creature token.\n{0}: Destroy target Reflection."
            ),
            "power": None,
            "toughness": None,
            "loyalty": None,
            "defense": None,
            "layout": "normal",
            "released_at": "2015-05-06",
            "colors": ["W"],
            "color_identity": ["W"],
            "keywords": [],
            "produced_mana": [],
            "legalities": {
                "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal",
                "competitivebrawl": "not_legal", "duel": "legal", "future": "not_legal",
                "gladiator": "not_legal", "historic": "not_legal", "legacy": "legal",
                "modern": "not_legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "not_legal", "paupercommander": "not_legal", "penny": "legal",
                "pioneer": "not_legal", "predh": "legal", "premodern": "legal",
                "standard": "not_legal", "standardbrawl": "not_legal", "timeless": "not_legal",
                "tlr": "not_legal", "vintage": "legal",
            },
            "faces": [],
            "cmc": 4.0,
        },
        {
            "oracle_id": "bd1e93da-7524-4bdd-9738-accd76bda7f7",
            "name": "Sarcomancy",
            "mana_cost": "{B}",
            "type_line": "Enchantment",
            "oracle_text": (
                "When this enchantment enters, create a 2/2 black Zombie creature token.\nAt the "
                "beginning of your upkeep, if there are no Zombies on the battlefield, this enchantment "
                "deals 1 damage to you."
            ),
            "power": None,
            "toughness": None,
            "loyalty": None,
            "defense": None,
            "layout": "normal",
            "released_at": "2015-05-06",
            "colors": ["B"],
            "color_identity": ["B"],
            "keywords": [],
            "produced_mana": [],
            "legalities": {
                "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal",
                "competitivebrawl": "not_legal", "duel": "legal", "future": "not_legal",
                "gladiator": "not_legal", "historic": "not_legal", "legacy": "legal",
                "modern": "not_legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "not_legal", "paupercommander": "not_legal", "penny": "legal",
                "pioneer": "not_legal", "predh": "legal", "premodern": "legal",
                "standard": "not_legal", "standardbrawl": "not_legal", "timeless": "not_legal",
                "tlr": "legal", "vintage": "legal",
            },
            "faces": [],
            "cmc": 1.0,
        },
    ],
    "rulings": [
        {
            "oracle_id": "42e041c0-ffbc-4bf8-a5aa-f0d14aad7112",
            "published_at": "2004-10-04",
            "source": "wotc",
            "comment": (
                "It checks if there are any Reflection tokens on the battlefield at the beginning of "
                "upkeep, and if there are it will not trigger at all. It will check again on resolution "
                "and will do nothing if a Reflection is on the battlefield at that time."
            ),
        },
    ],
}


class GlobalSubtypeUpkeepTests(InheritedNativeFixture, unittest.TestCase):
    """CR 603.4. Check the same public battlefield at upkeep and resolution."""

    from test_scheduled_player_triggers import ScheduledPlayerTriggerRuntimeTests as _Scheduled
    enter_upkeep = _Scheduled.enter_upkeep_from_untap
    reject = GlobalEmptyStateNativeTests.reject
    finish = GlobalEmptyStateNativeTests.finish

    @classmethod
    def setUpClass(cls):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from common import ROOT
        from native_database_fixture import finish_native_database
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        directory = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        pool = json.loads((fixtures / "shared-card-records.json").read_bytes())["cards"]
        names = ("Isamaru, Hound of Konda", "Plains", "Island", "Swamp", "Walking Corpse",
                 "Universal Automaton", "Grizzly Bears", "Crib Swap", "Unsummon", "Counterspell")
        extras = json.loads((fixtures / "conditional-exile-cards.json").read_bytes())["cards"]
        kindred, = [row for row in extras if row.get("name") == "Generic Kindred Zombie Enchantment"]
        cards = [*_SUBTYPE_ABSENCE_FIXTURE["cards"], kindred, *(pool[name] for name in names)]
        fixture = directory / "subtype-upkeep.json"
        fixture.write_text(json.dumps({**_SUBTYPE_ABSENCE_FIXTURE, "cards": cards}), encoding="utf-8")
        path = directory / "subtype-upkeep.sqlite3"
        build_fixture_database([fixture], path)
        finish_native_database(cls, path, deck_name="Global subtype upkeep")

    def board(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        private = self.add(game.engine, "Counterspell", seat="C", zone="hand", ref="private-upkeep-card")
        return game, private

    def tokens(self, game):
        return [card for card in game.state.cards.values() if card.zone == "battlefield" and card.is_token]

    def assert_token(self, game, subtype, color):
        token, = self.tokens(game)
        row = game.engine._public_object_query_result(token)
        self.assertEqual(("A", subtype + " Token"), (token.controller, token.printed_name))
        self.assertIn("creature", row.types)
        self.assertEqual((subtype.casefold(),), row.subtypes)
        self.assertEqual((color,), row.colors)
        self.assertEqual([2, 2], [game.engine._numeric_stat(token.object_id, key) for key in ("power", "toughness")])
        return token

    def test_originals_require_a_global_subtype_count_and_an_intervening_upkeep(self):
        from dataclasses import asdict
        from functools import cache
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.continuous_conditions import FixedPublicStateConditionKind, FixedPublicStateConditionSpec
        from quorune.oracle_ir import compile_oracle_card
        from scripts.build_test_database import _card_payload
        from test_controller_creature_keyword_absence import register_card

        profile = "commander_review"
        capability = "trigger.condition.fixed_public_state"
        withdraw = cache(self.verified_dependency_withdrawal())
        for expected, subtype, token in zip(_SUBTYPE_ABSENCE_FIXTURE["cards"], ("reflection", "zombie"),
                                             (True, None), strict=True):
            with self.subTest(name=expected["name"]):
                card = self.db.lookup(expected["name"], fuzzy=False)
                self.assertEqual(expected, {**_card_payload(card), "faces": list(card.faces)})
                self.assertCountEqual([row for row in _SUBTYPE_ABSENCE_FIXTURE["rulings"]
                                       if row["oracle_id"] == card.oracle_id], [asdict(r) for r in self.db.rulings(card)])
                ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=profile)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertEqual((), ir.material_residuals)
                for node in ir.faces[0].nodes:
                    self.assertEqual(node.text, card.oracle_text[node.span.start:node.span.end])
                report, semantics = register_card(self.db, self.registry, card.name)
                self.assertTrue(report["strict_capability_ready"], report["blockers"])
                self.assertEqual("capability_closed", report["trust_basis"])
                programs = semantics.programs_for_oracle(card.oracle_id)
                trigger, = [p for p in programs if p.event == "step.begin"]
                self.assertIn("intervening_condition", trigger.coverage)
                self.assertIn(capability, trigger.capability_dependencies)
                schedule, gate = trigger.event_condition["all"]
                self.assertEqual({"all": [
                    {"field": "player", "op": "eq", "value": "$source.controller"},
                    {"field": "step", "op": "eq", "value": "upkeep"},
                ]}, schedule)
                condition = FixedPublicStateConditionSpec.from_dict(gate["condition"])
                self.assertEqual((FixedPublicStateConditionKind.QUERY_COUNT_AT_MOST, 0),
                                 (condition.kind, condition.amount))
                self.assertIs(CharacteristicQuantityScope.ALL_ZONES, condition.quantity.scope)
                self.assertEqual(ObjectQuerySpec(zones=("battlefield",), subtypes_all=(subtype,), token=token),
                                 condition.quantity.query)
                self.assertTrue(any(p.event == ("activate" if token else "permanent.enter.self") for p in programs))
                for owner in (capability, "state_query.permanent.public_state_predicate"):
                    self.assert_shared_capability_required(card.oracle_id, owner, withdraw=withdraw)
                    denied = bind_semantic_program_runtime(trigger, capability_registry=withdraw(owner), profile=profile)
                    self.assertFalse(denied["strict"])
                    self.assertIn("capability:closure_untrusted", denied["blockers"])

    def test_unsupported_nouns_controllers_and_other_zones_stay_closed(self):
        from quorune.compiler.public_state_fact_queries import fixed_public_condition_query_extension

        for text in (
            "there are no Imaginary tokens on the battlefield",
            "there are no Reflection tokens you control on the battlefield",
            "there are no Zombies or Spirits on the battlefield",
            "there are no Zombies in your graveyard",
            "there are no Zombie on the battlefield",
            "there are no Zombies tokens on the battlefield",
            "there are no other Zombies on the battlefield",
        ):
            with self.subTest(text=text):
                self.assertIsNone(fixed_public_condition_query_extension(text))
        # CR 603.8 has a separate restricted state-trigger subscription.
        for noun in ("Zombies", "Reflection tokens"):
            gate = _state_condition(f"there are no {noun} on the battlefield", "Boundary")
            with self.assertRaises(ValueError):
                PublicStateTriggerSpec(gate, schema_version=2)

    def test_mirror_ignores_a_nontoken_changeling_but_can_destroy_it_or_the_new_token_for_zero(self):
        game, private = self.board(1116301)
        mirror = self.add(game.engine, "Spirit Mirror", zone="hand")
        changeling = self.add(game.engine, "Universal Automaton", seat="B")
        other = self.add(game.engine, "Grizzly Bears", seat="B")
        lands = [self.add(game.engine, "Plains", ref=f"mirror-land-{i}") for i in range(4)]
        scenario.prepare_checkpoint(self, game, mirror, changeling)
        self.cast(game, "A", mirror)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(all(game.state.cards[c.object_id].tapped for c in lands))
        self.assertFalse(self.tokens(game))
        game = self.replay(game, load=True)
        self.enter_upkeep(game, "B")
        self.assertEqual(0, self.trigger_count(game, mirror))
        self.enter_upkeep(game, "A")
        self.assertEqual(1, self.trigger_count(game, mirror))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        token = self.assert_token(game, "Reflection", "W")
        for target, zone in ((changeling, "graveyard"), (token, "outside")):
            self.priority(game, "A")
            actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            ability, = [row for row in actions if row["id"].startswith("activate:" + mirror.ref + ":")]
            self.assertIn(target.ref, ability["target_schema"]["legal_refs"])
            self.assertNotIn(other.ref, ability["target_schema"]["legal_refs"])
            command = {"action_id": ability["id"], "targets": [target.ref], "pay": "auto"}
            self.reject(game, "B", command)
            self.reject(game, "A", {**command, "targets": [other.ref]})
            scenario.accepted_action(self, game.act, "pilot:A", command)
            self.assertFalse(game.state.cards[mirror.object_id].tapped)
            self.assertIsNone(self.resolve(game))
            self.assertEqual(zone, game.state.cards[target.object_id].zone)
        self.assertFalse(self.tokens(game))
        self.assertEqual(0, self.trigger_count(game, mirror))
        self.finish(game, private)

    def test_sarcomancy_entry_makes_one_zombie_then_damage_waits_for_a_later_empty_upkeep(self):
        game, private = self.board(1116302)
        source = self.add(game.engine, "Sarcomancy", zone="hand")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Swamp")
        self.add(game.engine, "Island", seat="B")
        scenario.prepare_checkpoint(self, game, source, bounce)
        self.cast(game, "A", source)
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertFalse(self.tokens(game))
        self.assertIsNone(self.resolve(game))
        zombie = self.assert_token(game, "Zombie", "B")
        game = self.replay(game, load=True)
        self.enter_upkeep(game, "A")
        self.assertEqual(0, self.trigger_count(game, source))
        self.cast(game, "B", bounce, [zombie.ref])
        self.assertIsNone(self.resolve(game))
        self.assertFalse(self.tokens(game))
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertEqual(40, game.state.players["A"].life)
        game = self.replay(game, load=True)
        self.enter_upkeep(game, "A")
        self.assertEqual(1, self.trigger_count(game, source))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([39, 40, 40, 40], [game.state.players[seat].life for seat in "ABCD"])
        hits = [event for event in game.state.events
                if event.code == "effect.damage" and event.details.get("source") == source.ref]
        self.assertEqual(1, len(hits))
        self.assertEqual(("A", 1), (hits[0].details["target"], hits[0].details["amount"]))
        self.finish(game, private)

    def test_opposing_reflection_token_prevents_placement_until_the_next_upkeep(self):
        game, private = self.board(1116303)
        source = self.add(game.engine, "Spirit Mirror")
        self.assert_closed(game, source)
        game.engine.create_token("B", name="Reflection Token", reason="Opposing Reflection", characteristics={
            "type_line": "Token Creature — Reflection", "power": "2", "toughness": "2", "colors": ["W"],
        })
        token, = self.tokens(game)
        self.enter_upkeep(game, "A")
        self.assertEqual(0, self.trigger_count(game, source))
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        ability, = [row for row in actions if row["id"].startswith("activate:" + source.ref + ":")]
        scenario.accepted_action(self, game.act, "pilot:A",
                                 {"action_id": ability["id"], "targets": [token.ref], "pay": "auto"})
        self.assertIsNone(self.resolve(game))
        self.assertFalse(self.tokens(game))
        self.assertEqual(0, self.trigger_count(game, source))
        game = self.replay(game, load=True)
        self.enter_upkeep(game, "A")
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.assert_token(game, "Reflection", "W")
        self.finish(game, private)

    def test_opposing_kindred_and_changeling_prevent_sarcomancy_but_phased_out_zombies_do_not(self):
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.phasing import phase_out_permanent

        for name, phased in (("Generic Kindred Zombie Enchantment", False), ("Universal Automaton", False),
                             ("Walking Corpse", False), ("Walking Corpse", True)):
            with self.subTest(name=name, phased=phased):
                game, private = self.board(1116304)
                source = self.add(game.engine, "Sarcomancy")
                other = self.add(game.engine, name, seat="B")
                self.assert_closed(game, source)
                row = game.engine._public_object_query_result(other)
                self.assertIn("zombie", row.subtypes)
                if name == "Generic Kindred Zombie Enchantment":
                    self.assertNotIn("creature", row.types)
                if phased:
                    phase_out_permanent(game.engine, ContinuousObjectIdentity(other.object_id, other.logical_object_id),
                                        actor="B", reason="Phased before opposing upkeep")
                self.enter_upkeep(game, "A")
                self.assertEqual(phased, game.state.cards[other.object_id].phased_out)
                self.assertEqual(int(phased), self.trigger_count(game, source))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(39 if phased else 40, game.state.players["A"].life)
                self.finish(game, private)

    def test_both_upkeep_triggers_recheck_a_changeling_token_after_responses_and_reload(self):
        for name in ("Spirit Mirror", "Sarcomancy"):
            game, private = self.board(1116305)
            source = self.add(game.engine, name)
            target = self.add(game.engine, "Grizzly Bears", seat="B")
            swap = self.add(game.engine, "Crib Swap", seat="B", zone="hand")
            bounce = self.add(game.engine, "Unsummon", seat="D", zone="hand")
            for i in range(3):
                self.add(game.engine, "Plains", seat="B", ref=f"swap-land-{i}")
            self.add(game.engine, "Island", seat="D")
            for card in (source, swap, bounce):
                self.assert_closed(game, card)
            self.enter_upkeep(game, "A")
            trigger, = game.state.stack
            self.assertEqual((source.object_id, "A", "upkeep"),
                             (trigger.source_object_id, trigger.controller, trigger.context["step"]))
            self.priority(game, "B")
            self.reject(game, "B", {"action_id": "cast:" + swap.ref, "targets": [source.ref], "pay": "auto"})
            self.cast(game, "B", swap, [target.ref])
            self.resolve_top(game)
            token, = self.tokens(game)
            self.assertEqual("B", token.controller)
            self.assertTrue({"reflection", "zombie"} <= set(game.engine._public_object_query_result(token).subtypes))
            for remove in (False, True):
                with self.subTest(name=name, remove=remove):
                    resumed = self.replay(game, load=True)
                    if remove:
                        self.cast(resumed, "D", bounce, [token.ref])
                        self.resolve_top(resumed)
                        self.assertFalse(self.tokens(resumed))
                        resumed = self.replay(resumed, load=True)
                    self.assertEqual([trigger.ref], [item.ref for item in resumed.state.stack])
                    self.assertIsNone(self.resolve(resumed))
                    if not remove:
                        self.assertEqual([token.object_id], [c.object_id for c in self.tokens(resumed)])
                    elif name == "Spirit Mirror":
                        self.assert_token(resumed, "Reflection", "W")
                    else:
                        self.assertFalse(self.tokens(resumed))
                    self.assertEqual(39 if remove and name == "Sarcomancy" else 40, resumed.state.players["A"].life)
                    self.finish(resumed, private)
