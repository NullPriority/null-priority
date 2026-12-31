from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import json
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.record import authoritative_state_hash
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
import scenario_protocol_fixture as scenario
from quorune.activation_condition_model import activation_restriction_spec,ActivationConditionKind
from quorune.activation_usage import ActivationLimit,activation_usage_verdict,commit_activation_usage,ActivationUsageError
from quorune.oracle_ir import compile_oracle_card
from scripts.build_test_database import build_fixture_database
import test_activation_restriction_material as controls
from quorune.rules.evidence_storage import read_evidence_document
from native_database_fixture import native_database_teardown, finish_bound_native_database

ONCE='activation.usage.once_per_object'
HISTORY='activation.condition.current_turn_events'
NAMES=('Coffin Puppets','Dread Wanderer','Heron-Blessed Geist','Kuldotha Phoenix','Security Detail',
    'Cabal Inquisitor','Thought Shucker','In the Trenches','Hall of Oracles','Gutterbones')


class CompoundActivationRestrictionTests(unittest.TestCase):
    register_fixture_cards_on_add=True
    session=controls.ActivationRestrictionMaterialTests.session
    start=controls.ActivationRestrictionMaterialTests.start
    add=controls.ActivationRestrictionMaterialTests.add
    ready=controls.ActivationRestrictionMaterialTests.ready
    prepare=controls.ActivationRestrictionMaterialTests.prepare
    checkpoint=controls.ActivationRestrictionMaterialTests.checkpoint
    resolve=controls.ActivationRestrictionMaterialTests.resolve
    replay=controls.ActivationRestrictionMaterialTests.replay
    binding=controls.ActivationRestrictionMaterialTests.binding
    priority=controls.ActivationRestrictionMaterialTests.priority
    private_replay=controls.ActivationRestrictionMaterialTests.private_replay
    private=controls.ActivationRestrictionMaterialTests.private
    cast=controls.ActivationRestrictionMaterialTests.cast
    reject=controls.ActivationRestrictionMaterialTests.reject
    graveyard=controls.ActivationRestrictionMaterialTests.graveyard
    play_land=controls.ActivationRestrictionMaterialTests.play_land
    advance=controls.ActivationRestrictionMaterialTests.advance
    actions=controls.ActivationRestrictionMaterialTests.actions

    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();path=Path(cls.temp.name)/'compound-activations.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',ROOT/'tests/fixtures/compound-activation-restriction-cards.json'],path)
        finish_bound_native_database(cls, path, deck_name='Conjunctive activations')

    tearDownClass = native_database_teardown(temporary_attribute='temp')

    def until(self,s,predicate):
        for _ in range(600):
            s.engine.pump()
            if predicate(s):return
            decision=s.state.pending_decision;self.assertIsNotNone(decision)
            command=({'action_id':'pass'} if decision.kind=='priority' else
                {'action_id':'attack','attacks':{}} if decision.kind=='combat.attackers' else
                {'action_id':'block','blocks':{}} if decision.kind=='combat.blockers' else None)
            self.assertIsNotNone(command,decision.kind)
            result=s.act(s.pending_principals()[0],command);self.assertTrue(result.ok,result.summary)
        self.fail('Compound restriction journey did not reach the expected window')

    def action(self,s,c,ability_id,seat='A'):
        return next((a for a in self.actions(s,seat) if a['id']=='activate:'+c.ref+':'+ability_id),None)

    def activate(self,s,c,ability_id,targets=(),*,seat='A',**extra):
        self.priority(s,seat);row=self.action(s,c,ability_id,seat);self.assertIsNotNone(row,(c.printed_name,ability_id))
        command={'action_id':row['id'],'targets':list(targets),'pay':'auto',**extra}
        self.reject(s,command,'D' if seat!='D' else 'C');result=s.act('pilot:'+seat,command)
        self.assertTrue(result.ok,result.summary)

    def test_complete_conjunction_preserves_all_fields_and_refuses_partial_unknown_or_duplicate_clauses(self):
        spec=activation_restriction_spec('as a sorcery and only if you have one or fewer cards in hand')
        self.assertTrue(spec.sorcery_speed);self.assertEqual(1,spec.conditions[0].maximum)
        reverse=activation_restriction_spec('if you have one or fewer cards in hand and only as a sorcery')
        self.assertEqual(spec,reverse)
        spec=activation_restriction_spec('during your upkeep and only if you control a Swamp')
        self.assertEqual((ActivationConditionKind.CONTROLLERS_UPKEEP,ActivationConditionKind.PUBLIC_QUERY_COUNT),tuple(c.kind for c in spec.conditions))
        spec=activation_restriction_spec('if there are seven or more cards in your graveyard and only once')
        self.assertIs(ActivationLimit.ONCE_PER_OBJECT,spec.activation_limit);self.assertEqual(7,spec.conditions[0].minimum)
        for text in ['as a sorcery and only if the moon is hungry','once and only once each turn',
                'as a sorcery and only as a sorcery','if you control a Swamp and only if you control a Swamp',
                'if you control a Swamp or only during your upkeep','during your upkeep and only']:
            self.assertIsNone(activation_restriction_spec(text),text)
        once=activation_restriction_spec('once each turn');self.assertIs(ActivationLimit.ONCE_PER_TURN,once.activation_limit)
        self.assertEqual((),once.conditions);self.assertFalse(once.sorcery_speed)

    def test_once_per_object_is_distinct_from_turn_and_legacy_usage_fields(self):
        source=SimpleNamespace(annotations={},controller='A')
        self.assertTrue(activation_usage_verdict(source,ability_id='ab1',limit=ActivationLimit.ONCE_PER_OBJECT,turn_sequence=1).available)
        commit_activation_usage(source,ability_id='ab1',limit=ActivationLimit.ONCE_PER_OBJECT,turn_sequence=1)
        source.controller='B'
        self.assertFalse(activation_usage_verdict(source,ability_id='ab1',limit=ActivationLimit.ONCE_PER_OBJECT,turn_sequence=2).available)
        with self.assertRaises(ActivationUsageError):commit_activation_usage(source,ability_id='ab1',limit=ActivationLimit.ONCE_PER_OBJECT,turn_sequence=2)
        self.assertNotIn('exhaust_activations',source.annotations)
        self.assertTrue(activation_usage_verdict(source,ability_id='ab2',limit=ActivationLimit.ONCE_PER_OBJECT,turn_sequence=2).available)
        source.phased_out=True;source.phased_out=False
        self.assertFalse(activation_usage_verdict(source,ability_id='ab1',limit=ActivationLimit.ONCE_PER_OBJECT,turn_sequence=3).available)
        for value in ({},'ab1',['ab1','ab1'],[None],['']):
            malformed=SimpleNamespace(annotations={'once_per_object_activations':value})
            with self.assertRaises(ActivationUsageError):
                activation_usage_verdict(malformed,ability_id='ab1',limit=ActivationLimit.ONCE_PER_OBJECT,turn_sequence=1)

    def test_turn_event_conditions_use_sealed_kind_actor_recipient_and_current_turn_only(self):
        from quorune.model import TurnHistory,TurnHistoryEvent
        from quorune.rules.activation.turn_event_conditions import activation_turn_event_status
        cast=ActivationConditionKind.CONTROLLER_CAST_INSTANT_SORCERY_THIS_TURN
        loss=ActivationConditionKind.OPPONENT_LOST_LIFE_THIS_TURN
        state=SimpleNamespace(turn_sequence=4,turn_history=TurnHistory(turn_sequence=4),
            players={seat:SimpleNamespace(in_game=seat!='D',life=40) for seat in 'ABCD'})
        host=SimpleNamespace(state=state)
        cases=[
            (cast,TurnHistoryEvent('spell_cast',actor='A',types=('instant',)),True),
            (cast,TurnHistoryEvent('spell_cast',actor='A',types=('sorcery',)),True),
            (cast,TurnHistoryEvent('spell_cast',actor='B',types=('instant',)),False),
            (cast,TurnHistoryEvent('spell_cast',actor='A',types=('creature',)),False),
            (cast,TurnHistoryEvent('permanent_entered',actor='A',types=('instant',)),False),
            (loss,TurnHistoryEvent('player_lost_life',actor='A',target='B',amount=2),True),
            (loss,TurnHistoryEvent('player_lost_life',actor='B',target='A',amount=2),False),
            (loss,TurnHistoryEvent('player_lost_life',target='D',amount=2),False),
            (loss,TurnHistoryEvent('player_lost_life',target='B',amount=0),False),
            (loss,TurnHistoryEvent('player_gained_life',target='B',amount=2),False),
            (loss,TurnHistoryEvent('player_damaged',target='B',amount=3),False),
        ]
        for kind,event,expected in cases:
            state.turn_history.events[:]=[event]
            self.assertEqual('payable' if expected else 'unavailable',activation_turn_event_status(host,'A',kind)[0],event)
        for history in (None,TurnHistory(turn_sequence=3)):
            state.turn_history=history
            for kind in (cast,loss):self.assertEqual('unresolved',activation_turn_event_status(host,'A',kind)[0])
        state.turn_history=TurnHistory(turn_sequence=4,events=[TurnHistoryEvent('player_lost_life',target='B',amount=2)])
        self.assertEqual('unresolved',activation_turn_event_status(host,'A',ActivationConditionKind.CONTROLLERS_TURN)[0])
        self.assertEqual('unresolved',activation_turn_event_status(host,'A',cast.value)[0])

    def test_ten_originals_have_complete_registration_and_independent_new_runtime_minima(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        s=self.start(789000)
        for name in NAMES:
            source=self.add(s.engine,name,zone='hand');bound=self.binding(s,source)
            self.assertTrue(bound['strict_capability_ready'],(name,bound['blockers']))
            ir=compile_oracle_card(self.db.lookup(name),capability_registry=self.registry,capability_profile='commander_review')
            self.assertEqual('exact',ir.status,(name,ir.material_residuals))
            for program in s.engine.semantics.programs_for_oracle(source.oracle_id):
                for cap in (ONCE,HISTORY):
                    if cap not in program.capability_dependencies:continue
                    deps=tuple(c for c in program.capability_dependencies if c!=cap)
                    changed=replace(program,capability_dependencies=deps,
                        capability_closure=self.registry.closure(deps,profile='commander_review').to_dict() if deps else None)
                    result=bind_semantic_program_runtime(changed,capability_registry=self.registry,profile='commander_review')
                    self.assertFalse(result['strict']);self.assertIn('capability:undeclared_runtime_dependency:'+cap,result['blockers'])

    def test_dread_wanderer_cast_tapped_and_return_obeys_hand_and_sorcery_limits(self):
        for extra in (0,2):
            s=self.start(789010+extra);source=self.add(s.engine,'Dread Wanderer',zone='hand')
            kill=self.add(s.engine,'Murder',zone='hand')
            for i in range(extra):self.add(s.engine,'Generic Bound Plains',zone='hand',ref='compound-held-'+str(i))
            private=self.private(s);self.ready(s);self.cast(s,source);self.assertIsNone(self.resolve(s))
            self.assertTrue(s.state.cards[source.object_id].tapped)
            self.cast(s,kill,[source.ref]);self.assertIsNone(self.resolve(s))
            if extra:
                self.assertIsNone(self.action(s,source,'ab2'));self.reject(s,{'action_id':'activate:'+source.ref+':ab2','pay':'auto'},'A')
            else:
                self.activate(s,source,'ab2');s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
                self.assertEqual('battlefield',s.state.cards[source.object_id].zone);self.assertTrue(s.state.cards[source.object_id].tapped)
            self.private_replay(s,private)

    def test_thought_shucker_commits_one_use_and_bounce_returns_a_fresh_allowance(self):
        s=self.start(789020);source=self.add(s.engine,'Thought Shucker',zone='hand')
        bounce=self.add(s.engine,'Unsummon',zone='hand');self.graveyard(s,['Generic Bound Plains']*7)
        private=self.private(s);self.ready(s);self.cast(s,source);self.assertIsNone(self.resolve(s))
        hand=len(s.state.players['A'].zones['hand']);self.activate(s,source,'ab1')
        self.assertIn('once_per_object_activations',s.state.cards[source.object_id].annotations)
        self.assertEqual(['ab1'],s.state.cards[source.object_id].annotations['once_per_object_activations'])
        s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
        self.assertEqual(1,s.state.cards[source.object_id].counters['+1/+1']);self.assertEqual(hand+1,len(s.state.players['A'].zones['hand']))
        self.assertIsNone(self.action(s,source,'ab1'));self.reject(s,{'action_id':'activate:'+source.ref+':ab1','pay':'auto'},'A')
        logical=s.state.cards[source.object_id].logical_object_id
        self.cast(s,bounce,[source.ref]);self.assertIsNone(self.resolve(s));self.cast(s,s.state.cards[source.object_id]);self.assertIsNone(self.resolve(s))
        self.assertNotEqual(logical,s.state.cards[source.object_id].logical_object_id)
        self.activate(s,s.state.cards[source.object_id],'ab1');self.assertIsNone(self.resolve(s))
        self.assertEqual(1,s.state.cards[source.object_id].counters['+1/+1']);self.private_replay(s,private)

    def test_trenches_once_limit_keeps_target_scope_and_linked_return_across_reentry(self):
        s=self.start(789030);source=self.add(s.engine,'In the Trenches',zone='hand')
        own=self.add(s.engine,'Generic Bound Body');enemy=self.add(s.engine,'Grizzly Bears',seat='B')
        other=self.add(s.engine,'Sol Ring',seat='B');bounce=self.add(s.engine,'Boomerang',seat='B',zone='hand')
        s.state.players['B'].mana_pool['U']=2;private=self.private(s);self.ready(s)
        self.cast(s,source);self.assertIsNone(self.resolve(s));self.assertEqual(3,s.engine._numeric_stat(own.object_id,'power'))
        row=self.action(s,source,'ab2');self.assertIsNotNone(row)
        self.reject(s,{'action_id':row['id'],'targets':[own.ref],'pay':'auto'},'A')
        self.activate(s,source,'ab2',[enemy.ref]);self.assertIsNone(self.resolve(s));self.assertEqual('exile',s.state.cards[enemy.object_id].zone)
        self.assertIsNone(self.action(s,source,'ab2'))
        self.cast(s,bounce,[source.ref],seat='B');self.assertIsNone(self.resolve(s))
        self.assertEqual('battlefield',s.state.cards[enemy.object_id].zone)
        self.cast(s,s.state.cards[source.object_id]);self.assertIsNone(self.resolve(s))
        self.activate(s,s.state.cards[source.object_id],'ab2',[other.ref]);self.assertIsNone(self.resolve(s))
        self.assertEqual('exile',s.state.cards[other.object_id].zone);self.private_replay(s,private)

    def test_security_detail_uses_all_conditions_and_resets_its_turn_allowance(self):
        s=self.start(789040);source=self.add(s.engine,'Security Detail',zone='hand')
        bounce=self.add(s.engine,'Unsummon',zone='hand')
        for i in range(2):self.add(s.engine,'Plains',ref='compound-security-mana-'+str(i))
        private=self.private(s);self.ready(s);self.cast(s,source);self.assertIsNone(self.resolve(s))
        self.activate(s,source,'ab1');self.assertIsNone(self.resolve(s))
        token=next(c for c in s.state.cards.values() if c.is_token and c.zone=='battlefield' and c.controller=='A')
        self.assertEqual((1,1),tuple(s.engine._numeric_stat(token.object_id,k) for k in ['power','toughness']))
        self.cast(s,bounce,[token.ref]);self.assertIsNone(self.resolve(s));self.assertIsNone(self.action(s,source,'ab1'))
        self.until(s,lambda x:x.state.active_player=='B' and x.state.phase=='precombat_main')
        self.activate(s,source,'ab1');self.assertIsNone(self.resolve(s))
        self.assertEqual(1,sum(c.is_token and c.zone=='battlefield' and c.controller=='A' for c in s.state.cards.values()))
        self.private_replay(s,private)

    def test_cabal_sorcery_threshold_cost_is_checked_before_its_two_card_payment(self):
        for count in (6,7):
            s=self.start(789050+count);source=self.add(s.engine,'Cabal Inquisitor',zone='hand')
            self.add(s.engine,'Swamp',ref='compound-inquisitor-black-mana')
            self.add(s.engine,'Plains',ref='compound-inquisitor-generic-mana')
            graves=self.graveyard(s,['Generic Bound Plains']*count)
            victim=self.add(s.engine,'Generic Bound Growth',seat='B',zone='hand',ref='compound-victim-hand')
            private=self.private(s);self.ready(s);self.cast(s,source);self.assertIsNone(self.resolve(s))
            # Use the actual next turn to satisfy the source's tap acquisition restriction.
            self.until(s,lambda x:x.state.active_player=='A' and x.state.turn_sequence>1 and x.state.phase=='precombat_main')
            if count==6:
                self.assertIsNone(self.action(s,source,'ab1'));self.private_replay(s,private);continue
            self.activate(s,source,'ab1',['B'],cost_cards=[g.ref for g in graves[:2]])
            self.assertEqual(5,len(s.state.players['A'].zones['graveyard']))
            decision=self.resolve(s);self.assertIsNotNone(decision);self.assertEqual('pilot:B',s.pending_principals()[0])
            s=self.replay(s,load=True);result=s.act('pilot:B',{'action_id':'choose','cards':[victim.ref]})
            self.assertTrue(result.ok,result.summary);self.assertIsNone(self.resolve(s))
            self.assertEqual('graveyard',s.state.cards[victim.object_id].zone);self.private_replay(s,private)

    def test_coffin_requires_own_upkeep_swamp_and_both_lands_before_cost_payment(self):
        s=self.start(789070);source=self.add(s.engine,'Coffin Puppets',zone='hand')
        kill=self.add(s.engine,'Murder',zone='hand')
        swamp=self.add(s.engine,'Swamp');forest=self.add(s.engine,'Forest')
        private=self.private(s);self.ready(s);self.cast(s,source);self.assertIsNone(self.resolve(s))
        self.cast(s,kill,[source.ref]);self.assertIsNone(self.resolve(s));self.assertIsNone(self.action(s,source,'ab1'))
        self.until(s,lambda x:x.state.active_player=='A' and x.state.turn_sequence>1 and x.state.step=='upkeep')
        self.activate(s,source,'ab1',cost_cards=[swamp.ref,forest.ref])
        self.assertEqual('graveyard',s.state.cards[swamp.object_id].zone)
        self.assertEqual('graveyard',s.state.cards[forest.object_id].zone)
        self.assertIsNone(self.resolve(s));self.assertEqual('battlefield',s.state.cards[source.object_id].zone)
        self.private_replay(s,private)

    def test_heron_requires_own_enchantment_and_sorcery_but_not_after_exile_payment(self):
        for own in (False,True):
            s=self.start(789080+own);source=self.add(s.engine,'Heron-Blessed Geist',zone='hand')
            enchantment=self.add(s.engine,'Generic Compound Enchantment',seat='A' if own else 'B')
            kill=self.add(s.engine,'Murder',zone='hand')
            bounce=self.add(s.engine,'Boomerang',seat='B',zone='hand');s.state.players['B'].mana_pool['U']=2
            private=self.private(s);self.ready(s);self.cast(s,source);self.assertIsNone(self.resolve(s))
            self.assertIn('flying',s.engine._combat_keywords(s.state.cards[source.object_id]))
            self.cast(s,kill,[source.ref]);self.assertIsNone(self.resolve(s))
            if not own:self.assertIsNone(self.action(s,source,'ab2'));self.private_replay(s,private);continue
            self.activate(s,source,'ab2');self.assertEqual('exile',s.state.cards[source.object_id].zone)
            self.cast(s,bounce,[enchantment.ref],seat='B');self.assertIsNone(self.resolve(s))
            tokens=[c for c in s.state.cards.values() if c.is_token and c.zone=='battlefield' and c.controller=='A']
            self.assertEqual(2,len(tokens))
            for c in tokens:self.assertIn('flying',s.engine._combat_keywords(c));self.assertEqual((1,1),tuple(s.engine._numeric_stat(c.object_id,k) for k in ['power','toughness']))
            self.private_replay(s,private)

    def test_phoenix_requires_three_current_artifacts_in_own_upkeep(self):
        for count in (2,3):
            s=self.start(789090+count);source=self.add(s.engine,'Kuldotha Phoenix',zone='hand')
            kill=self.add(s.engine,'Murder',zone='hand')
            for i in range(count):self.add(s.engine,'Memnite',ref='compound-phoenix-artifact-'+str(i))
            for i in range(4):self.add(s.engine,'Plains',ref='compound-phoenix-mana-'+str(i))
            private=self.private(s);self.ready(s);self.cast(s,source);self.assertIsNone(self.resolve(s))
            self.assertTrue({'flying','haste'}<=s.engine._combat_keywords(s.state.cards[source.object_id]))
            self.cast(s,kill,[source.ref]);self.assertIsNone(self.resolve(s));self.assertIsNone(self.action(s,source,'ab2'))
            self.until(s,lambda x:x.state.active_player=='A' and x.state.turn_sequence>1 and x.state.step=='upkeep')
            if count==2:self.assertIsNone(self.action(s,source,'ab2'));self.private_replay(s,private);continue
            self.activate(s,source,'ab2');s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
            self.assertEqual('battlefield',s.state.cards[source.object_id].zone);self.private_replay(s,private)

    def test_hall_uses_a_real_own_spell_cast_even_when_countered_and_obeys_sorcery_timing(self):
        s=self.start(789100);source=self.add(s.engine,'Hall of Oracles',zone='hand')
        target=self.add(s.engine,'Grizzly Bears');bolt=self.add(s.engine,'Lightning Bolt',zone='hand')
        counter=self.add(s.engine,'Counterspell',seat='B',zone='hand');s.state.players['B'].mana_pool['U']=2
        private=self.private(s);self.ready(s);self.play_land(s,source)
        self.assertIsNone(self.action(s,source,'ab3'))
        self.cast(s,bolt,['B']);self.assertIsNone(self.action(s,source,'ab3'))
        victim=s.state.stack[-1].ref;self.cast(s,counter,[victim],seat='B');self.assertIsNone(self.resolve(s))
        self.assertEqual(40,s.state.players['B'].life)
        self.activate(s,source,'ab3',[target.ref]);self.assertIsNone(self.resolve(s))
        self.assertEqual(1,s.state.cards[target.object_id].counters['+1/+1']);self.private_replay(s,private)

    def test_gutterbones_return_reads_actual_opponent_life_loss_not_own_damage(self):
        for who in ('A','B'):
            s=self.start(789110+(who=='B'));source=self.add(s.engine,'Gutterbones',zone='hand')
            kill=self.add(s.engine,'Murder',zone='hand');bolt=self.add(s.engine,'Lightning Bolt',zone='hand')
            private=self.private(s);self.ready(s);self.cast(s,source);self.assertIsNone(self.resolve(s))
            self.assertTrue(s.state.cards[source.object_id].tapped)
            self.cast(s,kill,[source.ref]);self.assertIsNone(self.resolve(s));self.assertIsNone(self.action(s,source,'ab2'))
            self.cast(s,bolt,[who]);self.assertIsNone(self.resolve(s))
            if who=='A':self.assertIsNone(self.action(s,source,'ab2'))
            else:
                self.activate(s,source,'ab2');self.assertIsNone(self.resolve(s));self.assertEqual('hand',s.state.cards[source.object_id].zone)
            self.private_replay(s,private)

    def test_once_usage_is_not_spent_by_threshold_rejection_and_survives_turn_and_control_change(self):
        s=self.start(789120);source=self.add(s.engine,'Thought Shucker',zone='hand')
        self.graveyard(s,['Generic Bound Plains']*6)
        for i in range(7):self.add(s.engine,'Generic Bound Plains',seat='B',zone='graveyard',ref='compound-b-grave-'+str(i))
        enemy=self.add(s.engine,'Grizzly Bears',seat='B');kill=self.add(s.engine,'Murder',zone='hand')
        control=self.add(s.engine,'Control Magic',seat='B',zone='hand')
        for i,name in enumerate(('Island','Island','Plains','Plains')):
            self.add(s.engine,name,seat='B',ref='compound-control-mana-'+str(i))
        private=self.private(s);self.ready(s);self.cast(s,source);self.assertIsNone(self.resolve(s))
        self.assertIsNone(self.action(s,source,'ab1'))
        self.reject(s,{'action_id':'activate:'+source.ref+':ab1','pay':'auto'},'A')
        self.assertNotIn('once_per_object_activations',s.state.cards[source.object_id].annotations)
        self.cast(s,kill,[enemy.ref]);self.assertIsNone(self.resolve(s))
        self.activate(s,source,'ab1');self.assertIsNone(self.resolve(s))
        logical=s.state.cards[source.object_id].logical_object_id
        self.until(s,lambda x:x.state.active_player=='B' and x.state.phase=='precombat_main')
        self.cast(s,control,[source.ref],seat='B');self.assertIsNone(self.resolve(s))
        current=s.state.cards[source.object_id];self.assertEqual(('B',logical),(current.controller,current.logical_object_id))
        self.assertEqual(1,current.counters['+1/+1'])
        self.priority(s,'B');self.assertIsNone(self.action(s,current,'ab1','B'))
        self.reject(s,{'action_id':'activate:'+current.ref+':ab1','pay':'auto'},'B')
        self.private_replay(s,private)

    def test_stale_enchantment_condition_rejects_before_exile_cost(self):
        s=self.start(789130);source=self.add(s.engine,'Heron-Blessed Geist',zone='graveyard')
        enchantment=self.add(s.engine,'Generic Compound Enchantment')
        bounce=self.add(s.engine,'Boomerang',seat='B',zone='hand');s.state.players['B'].mana_pool['U']=2
        private=self.private(s);self.ready(s);row=self.action(s,source,'ab2');self.assertIsNotNone(row)
        self.cast(s,bounce,[enchantment.ref],seat='B');self.assertIsNone(self.resolve(s));self.priority(s,'A')
        self.assertIsNone(self.action(s,source,'ab2'));self.reject(s,{'action_id':row['id'],'pay':'auto'},'A')
        self.assertEqual('graveyard',s.state.cards[source.object_id].zone);self.private_replay(s,private)

    def test_hall_other_player_cast_and_actual_copy_do_not_create_own_cast_fact(self):
        s=self.start(789140);source=self.add(s.engine,'Hall of Oracles',zone='hand')
        bolt=self.add(s.engine,'Lightning Bolt',seat='B',zone='hand')
        copy=self.add(s.engine,'Reverberate',seat='B',zone='hand');s.state.players['B'].mana_pool['R']=3
        private=self.private(s);self.ready(s);self.play_land(s,source)
        self.cast(s,bolt,['C'],seat='B');original=s.state.stack[-1].ref
        self.cast(s,copy,[original],seat='B');decision=self.resolve(s)
        self.assertIsNotNone(decision);self.assertEqual('semantic.choice',decision.kind)
        self.reject(s,{'action_id':'choose','targets':['D']},'A');s=self.replay(s,load=True)
        result=s.act('pilot:B',{'action_id':'choose','targets':['D']});self.assertTrue(result.ok,result.summary)
        self.assertTrue(any(item.kind=='spell_copy' for item in s.state.stack));self.assertIsNone(self.resolve(s))
        self.assertEqual((37,37),(s.state.players['C'].life,s.state.players['D'].life))
        casts=s.engine._current_turn_history('spell_cast');self.assertEqual(2,len(casts));self.assertTrue(all(e.actor=='B' for e in casts))
        self.assertIsNone(self.action(s,source,'ab3'));self.reject(s,{'action_id':'activate:'+source.ref+':ab3','pay':'auto'},'A')
        self.private_replay(s,private)

    def test_hall_color_conversion_mana_remains_available_with_a_spell_on_the_stack(self):
        s=self.start(789145);source=self.add(s.engine,'Hall of Oracles',zone='hand')
        bolt=self.add(s.engine,'Lightning Bolt',seat='B',zone='hand');s.state.players['B'].mana_pool['R']=1
        private=self.private(s);self.ready(s);self.play_land(s,source);self.cast(s,bolt,['A'],seat='B')
        before=dict(s.state.players['A'].mana_pool);stack=len(s.state.stack)
        self.activate(s,source,'ab2',pay='manual',payment={'C':1},mana_output={'G':1})
        self.assertEqual((before['C']-1,before['G']+1),(s.state.players['A'].mana_pool['C'],s.state.players['A'].mana_pool['G']))
        self.assertEqual(stack,len(s.state.stack));self.assertTrue(s.state.cards[source.object_id].tapped)
        self.assertIsNone(self.resolve(s));self.assertEqual(37,s.state.players['A'].life);self.private_replay(s,private)

    def test_hall_qualifying_cast_fact_resets_on_the_next_turn(self):
        s=self.start(789150);source=self.add(s.engine,'Hall of Oracles',zone='hand')
        self.add(s.engine,'Grizzly Bears')
        bolt=self.add(s.engine,'Lightning Bolt',zone='hand');private=self.private(s);self.ready(s)
        self.play_land(s,source);self.cast(s,bolt,['B']);self.assertIsNone(self.resolve(s))
        self.assertIsNotNone(self.action(s,source,'ab3'))
        self.until(s,lambda x:x.state.active_player=='A' and x.state.turn_sequence>1 and x.state.phase=='precombat_main')
        self.assertFalse(s.state.cards[source.object_id].tapped);self.assertIsNone(self.action(s,source,'ab3'))
        self.reject(s,{'action_id':'activate:'+source.ref+':ab3','pay':'auto'},'A')
        before=s.state.players['A'].mana_pool['C'];self.activate(s,source,'ab1')
        self.assertEqual(before+1,s.state.players['A'].mana_pool['C']);self.private_replay(s,private)

    def test_gutterbones_nondamage_loss_and_missing_history_share_offer_and_commit(self):
        for history_available in (True,False):
            s=self.start(789160+history_available);source=self.add(s.engine,'Gutterbones',zone='graveyard')
            loss=self.add(s.engine,'Sign in Blood',zone='hand')
            if not history_available:s.state.turn_history=None
            private=self.private(s);self.ready(s);self.assertIsNone(self.action(s,source,'ab2'))
            self.cast(s,loss,['B']);self.assertIsNone(self.resolve(s));self.assertEqual(38,s.state.players['B'].life)
            if history_available:
                self.assertFalse(s.engine._current_turn_history('player_damaged'))
                self.activate(s,source,'ab2');self.assertIsNone(self.resolve(s));self.assertEqual('hand',s.state.cards[source.object_id].zone)
            else:
                self.assertIsNone(self.action(s,source,'ab2'));self.reject(s,{'action_id':'activate:'+source.ref+':ab2','pay':'auto'},'A')
                self.assertEqual('graveyard',s.state.cards[source.object_id].zone)
            self.private_replay(s,private)

    def test_verified_withdrawals_and_fresh_composition_usage_omissions_fail_closed(self):
        from capability_evidence_support import build_verified_capability_registry
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        declarations=read_evidence_document(ROOT/'platform/capability-evidence-declarations.json')
        for cap,name in [(ONCE,'Thought Shucker'),(HISTORY,'Hall of Oracles')]:
            value=deepcopy(raw);next(c for c in value['capabilities'] if c['id']==cap).update(status='blocked',blockers=['withdrawn compound activation authority'],dependency_fail_closed_status='not_run')
            registry = build_verified_capability_registry(value, declaration_source=declarations)
            ir=compile_oracle_card(self.db.lookup(name),capability_registry=registry,capability_profile='commander_review')
            self.assertNotEqual('exact',ir.status);blocks=[b for n in ir.material_residuals for b in n.blockers]
            self.assertTrue(any('status:'+cap+':blocked' in b for b in blocks),blocks);self.assertFalse(any('evidence_index:unverified' in b for b in blocks))
        method='test_ten_originals_have_complete_registration_and_independent_new_runtime_minima'
        with patch('quorune.activation_restriction_composition.compound_activation_restriction',return_value=None):
            with self.assertRaises(AssertionError):getattr(type(self)(method),method)()
        method='test_thought_shucker_commits_one_use_and_bounce_returns_a_fresh_allowance'
        with patch('quorune.rules.activation.payment_commit.commit_activation_usage',return_value=None):
            with self.assertRaises(AssertionError):getattr(type(self)(method),method)()
        method='test_gutterbones_return_reads_actual_opponent_life_loss_not_own_damage'
        with patch('quorune.rules.activation.turn_event_conditions.activation_turn_event_status',return_value=('payable',None)):
            with self.assertRaises(AssertionError):getattr(type(self)(method),method)()


class LiveBattlefieldActivationTests(InheritedNativeFixture, unittest.TestCase):
    cards = [
        {"oracle_id": "f695a073-7235-45c8-bc42-f1e29bb086ee", "name": "Groundling Pouncer",
         "mana_cost": "{1}{G/U}", "cmc": 2, "type_line": "Creature — Faerie",
         "oracle_text": ("{G/U}: This creature gets +1/+3 and gains flying until end of turn. "
                         "Activate only once each turn and only if an opponent controls a creature with flying."),
         "power": "2", "toughness": "1", "loyalty": None, "defense": None,
         "colors": ["G", "U"], "color_identity": ["G", "U"], "keywords": [], "produced_mana": [],
         "layout": "normal", "released_at": "2008-07-25", "faces": [],
         "legalities": {
             "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal", "competitivebrawl": "not_legal",
             "duel": "legal", "future": "not_legal", "gladiator": "not_legal", "historic": "not_legal",
             "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
             "pauper": "not_legal", "paupercommander": "not_legal", "penny": "legal", "pioneer": "not_legal",
             "predh": "legal", "premodern": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal",
             "timeless": "not_legal", "tlr": "legal", "vintage": "legal",
         }},
        {"oracle_id": "9360d30c-4556-4b41-bd50-08b4367e5efb", "name": "Sawback Manticore",
         "mana_cost": "{3}{R}{G}", "cmc": 5, "type_line": "Creature — Manticore",
         "oracle_text": ("{4}: This creature gains flying until end of turn.\n"
                         "{1}: This creature deals 2 damage to target attacking or blocking creature. "
                         "Activate only if this creature is attacking or blocking and only once each turn."),
         "power": "2", "toughness": "4", "loyalty": None, "defense": None,
         "colors": ["G", "R"], "color_identity": ["G", "R"], "keywords": [], "produced_mana": [],
         "layout": "normal", "released_at": "1996-10-08", "faces": [],
         "legalities": {
             "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal", "competitivebrawl": "not_legal",
             "duel": "legal", "future": "not_legal", "gladiator": "not_legal", "historic": "not_legal",
             "legacy": "legal", "modern": "not_legal", "oathbreaker": "legal", "oldschool": "not_legal",
             "pauper": "not_legal", "paupercommander": "not_legal", "penny": "legal", "pioneer": "not_legal",
             "predh": "legal", "premodern": "legal", "standard": "not_legal", "standardbrawl": "not_legal",
             "timeless": "not_legal", "tlr": "not_legal", "vintage": "legal",
         }},
    ]
    rulings = [
        {"oracle_id": "f695a073-7235-45c8-bc42-f1e29bb086ee", "published_at": "2008-08-01", "source": "wotc",
         "comment": ("It matters that an opponent controls a creature with flying only as you activate this "
                     "ability. Once you've activated it, Groundling Pouncer will still get +1/+3 and gain "
                     "flying, even if all of your opponents' creatures with flying leave the battlefield in "
                     "response to the ability or after the ability resolves.")},
    ]
    pouncer, manticore = (row["name"] for row in cards)
    actions = CompoundActivationRestrictionTests.actions
    activation = CompoundActivationRestrictionTests.action

    @classmethod
    def setUpClass(cls):
        from fixture_db_support import write_fixture_card_subset

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        source = folder / "live-battlefield-activation.json"
        source.write_text(json.dumps({
            "schema_version": 1, "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
            "cards": cls.cards, "rulings": cls.rulings,
        }), encoding="utf-8")
        support = [
            write_fixture_card_subset(fixtures, folder, basename + "-cards.json", names)
            for basename, names in (
                ("activation-target-view", {"Island", "Mountain"}),
                ("announced-x-activation", {"Wind Drake"}),
                ("activation-public-state", {"Security Detail", "Thought Shucker", "Vampire Bats", "Duskwielder"}),
            )
        ]
        database = folder / "live-battlefield-activation.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", source, *support], database)
        finish_bound_native_database(cls, database, deck_name="Live battlefield activations")

    def _lands(self, game, seat, *names):
        return [self.add(game.engine, name, seat=seat, ref=f"{seat}-land-{index}")
                for index, name in enumerate(names)]

    def _reload(self, game, private):
        for seat in "BCD":
            self.assertNotIn(private.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        resumed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(resumed.state))
        return resumed

    def _flying(self, game, card):
        return "flying" in game.engine._combat_keywords(game.state.cards[card.object_id])

    def _activate(self, game, seat, source, ability, *, targets=(), **fields):
        self.priority(game, seat)
        row = self.activation(game, game.state.cards[source.object_id], ability, seat)
        self.assertIsNotNone(row, (source.printed_name, ability))
        command = {"action_id": row["id"], "targets": list(targets), "pay": "auto", **fields}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:D", command)
        scenario.accepted_action(self, game.act, "pilot:" + seat, command)
        return command

    def _unavailable(self, game, seat, source, ability, command):
        self.priority(game, seat)
        self.assertIsNone(self.activation(game, game.state.cards[source.object_id], ability, seat))
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, command)

    def _hybrid_options(self, game, source):
        self.priority(game, "A")
        offer = self.activation(game, game.state.cards[source.object_id], "ab1")
        self.assertIsNotNone(offer)
        options = {option["label"]: option["id"] for option in offer["cost_options"]}
        self.assertEqual({"Pay {G}", "Pay {U}"}, set(options))
        return options

    def _assert_runtime_requirement(self, program, missing):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.activation.restriction_requirements import activation_restriction_runtime_dependencies

        self.assertIn(missing, program.capability_dependencies)
        deps = tuple(key for key in program.capability_dependencies if key != missing)
        closure = self.registry.closure(deps, profile="commander_review")
        self.assertTrue(closure.trusted, closure.blockers)
        stripped = replace(program, capability_dependencies=deps, capability_closure=closure.to_dict())
        self.assertIn(missing, activation_restriction_runtime_dependencies(stripped))
        denied = bind_semantic_program_runtime(stripped, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(denied["strict"])
        self.assertNotIn("capability:closure_binding_mismatch", denied["blockers"])
        self.assertIn("capability:undeclared_runtime_dependency:" + missing, denied["blockers"])

    def test_exact_restrictions_and_independent_ability_bindings(self):
        from quorune.activation_condition_model import ActivationCondition, ACTIVATION_PUBLIC_STATE_CAPABILITY
        from quorune.activation_usage import ACTIVATION_ONCE_PER_TURN_CAPABILITY
        from quorune.compiler.activated_mana_nodes import _activated_effect_material
        from quorune.compiler.public_state_queries import fixed_public_state_condition
        from quorune.continuous_conditions import FixedPublicStateConditionKind

        self.assertIsNone(fixed_public_state_condition(
            "an opponent controls a creature with flying", source_name=self.pouncer,
        ))
        withdraw = self.verified_dependency_withdrawal()
        for index, row in enumerate(self.cards):
            with self.subTest(name=row["name"]):
                game = self.session(612501200 + index)
                record = self.db.lookup(row["name"], fuzzy=False)
                self.assertEqual(row["oracle_id"], record.oracle_id)
                self.assertEqual([r["comment"] for r in self.rulings if r["oracle_id"] == record.oracle_id],
                                 [r.comment for r in self.db.rulings(record)])
                ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                lines = row["oracle_text"].splitlines()
                self.assertEqual(lines, [record.oracle_text[node.span.start:node.span.end] for node in ir.faces[0].nodes])
                source = self.add(game.engine, row["name"])
                self.assert_closed(game, source)
                abilities = game.engine._activated_abilities(source)
                self.assertEqual(["ab1", "ab2"] if index else ["ab1"], [ability.ability_id for ability in abilities])
                restricted = abilities[-1]
                self.assertIs(ActivationLimit.ONCE_PER_TURN, restricted.activation_limit)
                self.assertEqual(lines[-1].split(": ", 1)[1].split(" Activate only ")[0],
                                 _activated_effect_material(restricted, source_name=record.name))
                condition, = restricted.activation_conditions
                self.assertIs(ActivationConditionKind.FIXED_PUBLIC_STATE, condition.kind)
                self.assertEqual(condition, ActivationCondition.from_dict(condition.to_dict()))
                if index:
                    self.assertIsNone(abilities[0].activation_limit)
                    self.assertFalse(abilities[0].activation_conditions)
                    self.assertIs(FixedPublicStateConditionKind.SOURCE_MATCHES_QUERY, condition.public_state.kind)
                    self.assertTrue(condition.public_state.predicate.state_predicate.attacking_or_blocking)
                else:
                    self.assertIs(FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST, condition.public_state.kind)
                    self.assertEqual(1, condition.public_state.amount)
                    quantity = condition.public_state.quantity
                    self.assertEqual(("opponent_zones", 6), (quantity.scope.value, quantity.schema_version))
                    self.assertEqual(("creature",), quantity.query.types_all)
                    self.assertEqual(("flying",), quantity.query.keywords_all)
                programs = game.engine.semantics.programs_for_oracle(record.oracle_id)
                self.assertEqual(len(lines), len(programs))
                program, = (p for p in programs if p.ability_id == "ability:" + restricted.ability_id)
                self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
                if not index:
                    self.assertIn("activation.mana_cost.fixed_complex", program.capability_dependencies)
                for required in (ACTIVATION_PUBLIC_STATE_CAPABILITY, ACTIVATION_ONCE_PER_TURN_CAPABILITY):
                    with self.subTest(missing=required):
                        self.assert_shared_capability_required(record.oracle_id, required, withdraw=withdraw)
                        self._assert_runtime_requirement(program, required)

    def test_runtime_limits_distinguish_ordinary_boast_object_twice_and_unrestricted_activations(self):
        from quorune.activation_usage import (
            ACTIVATION_ONCE_PER_OBJECT_CAPABILITY as per_object,
            ACTIVATION_ONCE_PER_TURN_CAPABILITY as per_turn,
            ACTIVATION_TWICE_PER_TURN_CAPABILITY as twice_per_turn,
        )
        from quorune.boast import BOAST_CAPABILITY
        from quorune.rules.activation.restriction_requirements import activation_restriction_runtime_dependencies

        family = {per_turn, twice_per_turn, per_object, BOAST_CAPABILITY}
        cases = (
            ("Security Detail", ActivationLimit.ONCE_PER_TURN, {per_turn}),
            ("Duskwielder", ActivationLimit.ONCE_PER_TURN, {per_turn, BOAST_CAPABILITY}),
            ("Thought Shucker", ActivationLimit.ONCE_PER_OBJECT, {per_object}),
            ("Vampire Bats", ActivationLimit.TWICE_PER_TURN, {twice_per_turn}),
            (self.manticore, None, set()),
        )
        for index, (name, limit, expected) in enumerate(cases):
            with self.subTest(name=name):
                game = self.session(612501250 + index)
                source = self.add(game.engine, name)
                self.assert_closed(game, source)
                ability, = (a for a in game.engine._activated_abilities(source) if a.activation_limit is limit)
                program, = (p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                            if p.ability_id == "ability:" + ability.ability_id)
                required = activation_restriction_runtime_dependencies(program)
                self.assertCountEqual(expected, [key for key in required if key in family])
                self.assertEqual(expected, family.intersection(program.capability_dependencies))
                for missing in sorted(expected):
                    with self.subTest(missing=missing):
                        self._assert_runtime_requirement(program, missing)

    def test_incomplete_compound_and_unowned_qualifiers_stay_unresolved(self):
        for row, phrase, alteration in (
            (self.cards[0], "a creature with flying", "a creature with flying and ward"),
            (self.cards[1], "attacking or blocking and", "attacking or blocking alone and"),
        ):
            record = self.db.lookup(row["name"], fuzzy=False)
            tail = row["oracle_text"].split("Activate only ")[1].rstrip(".")
            for changed in (tail.replace(phrase, alteration), tail + " and only once each turn",
                            tail.replace(" and only ", " or only "), tail + " and only if you own a comet"):
                with self.subTest(name=record.name, restriction=changed):
                    self.assertIsNone(activation_restriction_spec(changed, source_name=record.name))
                    bad = replace(record, oracle_text=record.oracle_text.replace(tail, changed))
                    ir = compile_oracle_card(bad, capability_registry=self.registry, capability_profile="commander_review")
                    self.assertNotEqual("exact", ir.status)
                    self.assertTrue(ir.material_residuals)

    def test_pouncer_sees_gained_opposing_flying_only_at_activation_and_pays_either_color(self):
        for index, color in enumerate(("G", "U")):
            with self.subTest(color=color):
                game = self.session(612501210 + index)
                source = self.add(game.engine, self.pouncer)
                opponent = self.add(game.engine, self.manticore, seat="B")
                self.add(game.engine, "Wind Drake")
                bounce = self.add(game.engine, "Unsummon", seat="C", zone="hand")
                private = self.add(game.engine, "Grizzly Bears", zone="hand", ref="private-bear")
                green, blue = self._lands(game, "A", "Forest", "Island")
                self._lands(game, "B", *(["Mountain"] * 4))
                self._lands(game, "C", "Island")
                scenario.prepare_checkpoint(self, game, source, opponent, bounce)
                command = {"action_id": f"activate:{source.ref}:ab1", "pay": "auto"}
                self._unavailable(game, "A", source, "ab1", command)
                self._activate(game, "B", opponent, "ab1")
                self._unavailable(game, "A", source, "ab1", command)
                self.assertIsNone(self.resolve(game))
                self.assertTrue(self._flying(game, opponent))
                options = self._hybrid_options(game, source)
                assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, "cost_option": "invalid"})
                self._activate(game, "A", source, "ab1", cost_option=options["Pay {" + color + "}"])
                self.assertEqual((color == "G", color == "U"),
                                 tuple(game.state.cards[card.object_id].tapped for card in (green, blue)))
                game = self._reload(game, private)
                if index:
                    self.assertIsNone(self.resolve(game))
                    self.assertTrue(self._flying(game, source))
                self.cast_for(game, "C", bounce, [opponent.ref])
                self.resolve_top(game)
                self.assertEqual("hand", game.state.cards[opponent.object_id].zone)
                if not index:
                    self.assertFalse(self._flying(game, source))
                    self.assertEqual(1, len(game.state.stack))
                self.assertIsNone(self.resolve(game))
                self.assertTrue(self._flying(game, source))
                self.assertEqual((3, 4), tuple(game.engine._numeric_stat(source.object_id, stat)
                                              for stat in ("power", "toughness")))
                self._reload(game, private)

    def test_pouncer_rechecks_a_stale_offer_when_the_only_opposing_flier_changes_control(self):
        game = self.session(612501220)
        source = self.add(game.engine, self.pouncer)
        flyer = self.add(game.engine, "Wind Drake", seat="C")
        control = self.add(game.engine, "Control Magic", zone="hand")
        private = self.add(game.engine, "Grizzly Bears", zone="hand", ref="private-bear")
        self._lands(game, "A", *(["Island"] * 5), "Forest")
        scenario.prepare_checkpoint(self, game, source, control)
        options = self._hybrid_options(game, source)
        command = {"action_id": f"activate:{source.ref}:ab1", "pay": "auto", "cost_option": options["Pay {U}"]}
        self.cast_for(game, "A", control, [flyer.ref])
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[flyer.object_id]
        self.assertEqual(("C", "A"), (current.owner, current.controller))
        self.assertTrue(self._flying(game, flyer))
        self._unavailable(game, "A", source, "ab1", command)
        self.assertFalse(self._flying(game, source))
        self._reload(game, private)

    def test_pouncer_uses_once_per_turn_before_resolution_and_resets_on_the_next_players_turn(self):
        from runtime_assertion_support import advance_journey_until

        game = self.session(612501221)
        source = self.add(game.engine, self.pouncer, zone="hand")
        self.add(game.engine, "Wind Drake", seat="B")
        private = self.add(game.engine, "Grizzly Bears", zone="hand", ref="private-bear")
        self._lands(game, "A", *(["Forest", "Island"] * 4))
        scenario.prepare_checkpoint(self, game, source)
        offer = self.action(game, "A", source)
        choice = next(option for option in offer["cost_options"] if option["requirements"].get("G"))
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": offer["id"], "cost_option": choice["id"], "pay": "auto",
        })
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        options = self._hybrid_options(game, source)
        command = self._activate(game, "A", source, "ab1", cost_option=options["Pay {G}"])
        self._unavailable(game, "A", source, "ab1", command)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(self._flying(game, source))
        self._unavailable(game, "A", source, "ab1", command)
        advance_journey_until(self, game, lambda s: s.state.active_player == "B" and s.state.phase == "precombat_main")
        game = self._reload(game, private)
        self.assertFalse(self._flying(game, source))
        self.assertEqual((2, 1), tuple(game.engine._numeric_stat(source.object_id, stat)
                                      for stat in ("power", "toughness")))
        options = self._hybrid_options(game, source)
        self._activate(game, "A", source, "ab1", cost_option=options["Pay {U}"])
        self.assertIsNone(self.resolve(game))
        self.assertTrue(self._flying(game, source))
        self.assertEqual(4, game.engine._numeric_stat(source.object_id, "toughness"))
        self._reload(game, private)

    def _combat(self, seed, *, blocking):
        game = self.session(seed)
        seat = "B" if blocking else "A"
        source = self.add(game.engine, self.manticore, seat=seat)
        target = self.add(game.engine, "Generic Bound Body", seat="A" if blocking else "B")
        attacker, blocker = (target, source) if blocking else (source, target)
        attacker.acquired_control_turn_count = -1
        private = self.add(game.engine, "Wind Drake", zone="hand", ref="hidden-drake")
        other = self.add(game.engine, "Grizzly Bears", seat="C")
        bounce = self.add(game.engine, "Unsummon", seat="C", zone="hand")
        self._lands(game, "C", "Island")
        self._lands(game, seat, *(["Mountain"] * 10))
        scenario.prepare_checkpoint(self, game, source, target, bounce)
        self.priority(game, seat)
        self.assertIsNotNone(self.activation(game, source, "ab1", seat))
        self.assertIsNone(self.activation(game, source, "ab2", seat))
        self.attack(game, [(attacker, "B")])
        self.priority(game, seat)
        if blocking:
            self._unavailable(game, seat, source, "ab2", {
                "action_id": f"activate:{source.ref}:ab2", "targets": [attacker.ref], "pay": "auto",
            })
        else:
            self.assertEqual([attacker.ref], self.activation(game, source, "ab2", seat)["target_schema"]["legal_refs"])
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
        scenario.accepted_action(self, game.act, "pilot:B", {
            "action_id": "block", "blocks": {blocker.ref: attacker.ref},
        })
        self.priority(game, seat)
        damage = self.activation(game, source, "ab2", seat)
        self.assertCountEqual([attacker.ref, blocker.ref], damage["target_schema"]["legal_refs"])
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, {
            "action_id": damage["id"], "targets": [other.ref], "pay": "auto",
        })
        return game, seat, source, target, private, bounce

    def test_manticore_attacking_or_blocking_limits_only_damage_and_keeps_both_target_roles(self):
        for index, blocking in enumerate((False, True)):
            with self.subTest(blocking=blocking):
                game, seat, source, target, private, _ = self._combat(612501230 + index, blocking=blocking)

                def spent():
                    return sum(card.tapped for card in game.state.cards.values()
                               if card.controller == seat and card.zone == "battlefield" and card.printed_name == "Mountain")

                command = self._activate(game, seat, source, "ab2", targets=[target.ref])
                self.assertEqual(1, spent())
                self._unavailable(game, seat, source, "ab2", command)
                game = self._reload(game, private)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(2, game.state.cards[target.object_id].marked_damage)
                self.assertEqual(0, game.state.cards[source.object_id].marked_damage)
                self._unavailable(game, seat, source, "ab2", command)
                for total in (5, 9):
                    self._activate(game, seat, source, "ab1")
                    self.assertEqual(total, spent())
                    self.assertIsNone(self.resolve(game))
                    self.assertTrue(self._flying(game, source))
                self._unavailable(game, seat, source, "ab2", command)
                self._reload(game, private)

    def test_manticore_source_departure_preserves_damage_but_target_departure_stops_it(self):
        for index, departing in enumerate(("source", "target")):
            with self.subTest(departing=departing):
                game, seat, source, target, private, bounce = self._combat(612501240 + index, blocking=False)
                command = self._activate(game, seat, source, "ab2", targets=[target.ref])
                returned = source if departing == "source" else target
                self.cast_for(game, "C", bounce, [returned.ref])
                self.resolve_top(game)
                self.assertEqual("hand", game.state.cards[returned.object_id].zone)
                game = self._reload(game, private)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(2 if departing == "source" else 0, game.state.cards[target.object_id].marked_damage)
                if departing == "target":
                    self._unavailable(game, seat, source, "ab2", {**command, "targets": [source.ref]})
                self._reload(game, private)
