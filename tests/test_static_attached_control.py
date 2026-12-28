from __future__ import annotations

import json
from pathlib import Path
from dataclasses import replace
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from common import ROOT, resolve_pinned_card_db
from inherited_composition_fixture import SelectedCatalogFixture
import scenario_protocol_fixture as scenario
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.attached_control import AttachedControlSpec
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database
from test_qualified_zone_event_queries import query_record
import test_bound_effect_programs as witnesses
from native_database_fixture import native_database_teardown, finish_bound_native_database, finish_native_database
from tests.engine_card_fixture_support import bind_witness_methods


class StaticAttachedControlCompilerTests(unittest.TestCase):
    def test_exact_attached_control_descriptor_and_source_span(self):
        text='You control enchanted creature.'
        ir=compile_oracle_card(query_record(text),capability_registry=load_default_capability_registry())
        self.assertEqual('exact',ir.status,ir.material_residuals)
        node=ir.faces[0].nodes[0]
        self.assertEqual(AttachedControlSpec().to_descriptor(),dict(node.handlers[0]))
        self.assertEqual((0,len(text)),(node.span.start,node.span.end))
        self.assertIn('continuous.control.attached_source',node.capability_dependencies)

    def test_malformed_and_conditional_static_control_remain_closed(self):
        for value in ({'schema_version':True}, {**AttachedControlSpec().to_descriptor(),'controller':'owner'},
                      {**AttachedControlSpec().to_descriptor(),'extra':1}):
            with self.assertRaises(ValueError):AttachedControlSpec.from_descriptor(value)
        for text in ('You control enchanted creature as long as it is tapped.','You control enchanted player.',
                     'You control all creatures enchanted player controls.'):
            self.assertNotEqual('exact',compile_oracle_card(query_record(text),capability_registry=load_default_capability_registry()).status)

    def test_static_controller_dependencies_and_cycle_follow_timestamp_order(self):
        from quorune.attached_control import layer_two_controller_map
        from quorune.continuous_effect_model import ContinuousEffect,ContinuousEffectOrigin,ContinuousEffectRelation,ContinuousObjectIdentity,ContinuousOperation,Layer
        cards={name:SimpleNamespace(object_id=name,logical_object_id=name+'@0',zone='battlefield',controller=controller) for name,controller in [('one','A'),('two','B'),('body','C')]}
        def effect(source,target,time):
            return ContinuousEffect(effect_id=source+'-control',source_id=source,layer=Layer.CONTROL,sublayer='2',timestamp=time,
                operations=(ContinuousOperation('set_controller',cards[source].controller),),origin=ContinuousEffectOrigin.STATIC_ABILITY,
                relation=ContinuousEffectRelation.SOURCE_ATTACHED_TO_OBJECT,related_object=ContinuousObjectIdentity(target,target+'@0'))
        host=SimpleNamespace(state=SimpleNamespace(cards=cards))
        chain=(effect('one','body',1),effect('two','one',2))
        self.assertEqual({'one':'B','body':'B'},layer_two_controller_map(host,(),chain))
        cycle=(effect('one','two',1),effect('two','one',2))
        self.assertEqual({'one':'A','two':'A'},layer_two_controller_map(host,(),cycle))
        self.assertEqual(layer_two_controller_map(host,(),cycle),layer_two_controller_map(host,(),tuple(reversed(cycle))))
        from quorune.continuous_effect_model import ContinuousEffectDuration
        origins=tuple(ContinuousEffect(effect_id='control-origin:'+card.logical_object_id,source_id=card.object_id,layer=Layer.CONTROL,
            sublayer='2',timestamp=0,operations=(ContinuousOperation('set_controller',card.controller),),origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.ZONE_OBJECT,locked_objects=(ContinuousObjectIdentity(card.object_id,card.logical_object_id),)) for card in cards.values())
        cards['one'].controller='B';cards['two'].controller='A'
        self.assertEqual({'one':'A','two':'A','body':'C'},layer_two_controller_map(host,origins,cycle))


@bind_witness_methods(witnesses.BoundEffectProgramRuntimeTests, "session", "add", "ready", "checkpoint", "resolve", "replay")
class StaticAttachedControlRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'aura-control.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',ROOT/'tests/fixtures/static-attached-control.json',ROOT/'tests/fixtures/batched-public-assurance-cards.json'],path)
        finish_bound_native_database(cls, path, deck_name='Static control')
    tearDownClass = native_database_teardown()

    def cast(self,session,spell,target):
        for _ in range(8):
            if session.pending_principals()[0]=='pilot:'+spell.owner:break
            result=session.act(session.pending_principals()[0],{'action_id':'pass'});self.assertTrue(result.ok,result.summary)
        principal=session.pending_principals()[0]
        action=next(a for a in session.packet(principal,full=True)['decision']['ctx']['legal']['actions'] if a.get('card')==spell.ref)
        self.assertIn(target.ref,action['target_schema']['legal_refs'])
        accepted=session.act(principal,{'action_id':action['id'],'targets':[target.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)

    def test_actual_aura_cast_controls_recipient_and_bounce_restores_initial_custody(self):
        from quorune.control_effects import change_control
        session=self.session(303001);engine=session.engine
        body=self.add(engine,'Generic Bound Mentor',seat='B')
        self.add(engine,'Generic Bound Body',ref='mentor-target')
        change_control(engine,body.object_id,'C')
        aura=self.add(engine,'Mind Control',zone='hand')
        bounce=self.add(engine,'Generic Aura Control Bounce',zone='hand')
        action=self.ready(session,aura,{'U':3,'C':4});self.checkpoint(session)
        self.assertIn(body.ref,action['target_schema']['legal_refs'])
        before=authoritative_state_hash(session.state)
        rejected=session.act('pilot:B',{'action_id':action['id'],'targets':[body.ref],'pay':'auto'})
        self.assertFalse(rejected.ok);self.assertEqual(before,authoritative_state_hash(session.state))
        self.cast(session,aura,body)
        self.assertEqual('A',session.state.cards[body.object_id].controller)
        self.assertEqual(body.object_id,session.state.cards[aura.object_id].attached_to)
        self.assertEqual('B',session.state.cards[body.object_id].owner)
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        self.assertFalse(any(a['id'].startswith('activate:'+body.ref+':') for a in actions))
        self.assertEqual(session.state.players['A'].turns_begun,session.state.cards[body.object_id].acquired_control_turn_count)
        self.replay(session,load=True)
        self.cast(session,bounce,aura)
        self.assertEqual('C',session.state.cards[body.object_id].controller)
        self.assertEqual('hand',session.state.cards[aura.object_id].zone)
        self.assertEqual(body.object_id,session.state.players['C'].zones['battlefield'][-1])
        self.replay(session)

    def test_static_source_omission_mutant_is_killed_by_actual_aura_cast(self):
        session=self.session(303002);engine=session.engine
        body=self.add(engine,'Generic Bound Body',seat='B')
        aura=self.add(engine,'Mind Control',zone='hand')
        self.ready(session,aura,{'U':2,'C':3})
        with patch('quorune.control_effects.static_attachment_control_effects',return_value=()):
            self.cast(session,aura,body)
            with self.assertRaises(AssertionError):self.assertEqual('A',session.state.cards[body.object_id].controller)

    def priority(self,session,seat):
        session.engine.permissions.invalidate_current();session.state.pending_decision=None
        session.state.active_player=seat;session.state.phase='precombat_main';session.state.step='main'
        session.engine._grant_priority(seat);session.engine.pump()

    def test_overlapping_static_auras_and_later_resolution_share_timestamp_order(self):
        session=self.session(303003);engine=session.engine
        body=self.add(engine,'Generic Bound Body',seat='B')
        a=self.add(engine,'Mind Control',zone='hand',ref='a-control')
        c=self.add(engine,'Mind Control',zone='hand',seat='C',ref='c-control')
        bounces=[self.add(engine,'Generic Aura Control Bounce',zone='hand',ref='bounce-'+str(i)) for i in range(2)]
        treason=self.add(engine,'Act of Treason',seat='D',zone='hand')
        self.ready(session,a,{'U':4,'C':3});self.checkpoint(session)
        self.cast(session,a,body);self.replay(session)
        session.state.players['C'].mana_pool.update({'U':2,'C':3});self.priority(session,'C');self.checkpoint(session)
        self.cast(session,c,body);self.assertEqual('C',session.state.cards[body.object_id].controller);self.replay(session)
        session.state.players['D'].mana_pool.update({'R':1,'C':2});self.priority(session,'D');self.checkpoint(session)
        self.cast(session,treason,body);self.assertEqual('D',session.state.cards[body.object_id].controller);self.replay(session)
        self.priority(session,'A');self.checkpoint(session)
        self.cast(session,bounces[0],c)
        self.assertEqual('D',session.state.cards[body.object_id].controller);self.replay(session)
        from quorune.continuous_effect_state import expire_end_of_turn_continuous_effects
        expire_end_of_turn_continuous_effects(session.state)
        engine._stabilize();session.state.players['A'].mana_pool['U']=1;self.priority(session,'A');self.checkpoint(session)
        self.assertEqual('A',session.state.cards[body.object_id].controller)
        self.cast(session,bounces[1],a)
        self.assertEqual('B',session.state.cards[body.object_id].controller);self.replay(session)

    def test_controlling_the_aura_changes_its_recipient_control_and_restores_chain(self):
        session=self.session(303004);engine=session.engine
        body=self.add(engine,'Generic Bound Body',seat='B')
        aura=self.add(engine,'Mind Control',zone='hand',ref='inner-control')
        outer=self.add(engine,'Steal Enchantment',zone='hand',seat='C')
        bounce=self.add(engine,'Generic Aura Control Bounce',zone='hand',seat='C')
        self.ready(session,aura,{'U':2,'C':3});self.checkpoint(session)
        self.cast(session,aura,body);self.replay(session)
        session.state.players['C'].mana_pool.update({'U':3});self.priority(session,'C');self.checkpoint(session)
        self.cast(session,outer,aura)
        self.assertEqual('C',session.state.cards[aura.object_id].controller)
        self.assertEqual('C',session.state.cards[body.object_id].controller)
        self.assertEqual('A',session.state.cards[aura.object_id].owner)
        self.replay(session,load=True)
        self.cast(session,bounce,outer)
        self.assertEqual('A',session.state.cards[aura.object_id].controller)
        self.assertEqual('A',session.state.cards[body.object_id].controller)
        self.replay(session)

    def test_losing_aura_ability_restores_control_and_blink_breaks_attachment(self):
        session=self.session(303005);engine=session.engine
        body=self.add(engine,'Generic Bound Body',seat='B')
        aura=self.add(engine,'Mind Control',zone='hand')
        song=self.add(engine,'Generic Aura Ability Loss',zone='hand')
        self.ready(session,aura,{'U':4,'G':1,'C':8});self.checkpoint(session)
        self.cast(session,aura,body)
        self.cast(session,song,aura)
        self.assertEqual('B',session.state.cards[body.object_id].controller,
            {'body_identity':session.state.cards[body.object_id].logical_object_id,'aura_zone':session.state.cards[aura.object_id].zone,
             'aura_attached':session.state.cards[aura.object_id].attached_to,'journal':[e.to_dict() for e in session.state.continuous_effects]})
        self.assertEqual('graveyard',session.state.cards[song.object_id].zone)
        self.assertEqual('graveyard',session.state.cards[aura.object_id].zone)
        self.replay(session)

    def test_later_layer_aura_ability_loss_keeps_prior_layer_two_control(self):
        from quorune.continuous_effect_model import ContinuousEffect,ContinuousEffectOrigin,ContinuousEffectDuration,ContinuousObjectIdentity,ContinuousOperation,Layer
        from quorune.continuous_effect_state import commit_continuous_effect
        session=self.session(303007);engine=session.engine
        body=self.add(engine,'Generic Bound Body',seat='B');aura=self.add(engine,'Mind Control',zone='hand')
        self.ready(session,aura,{'U':2,'C':3});self.cast(session,aura,body)
        effect=ContinuousEffect(effect_id='diagnostic-aura-ability-loss',source_id='diagnostic-stack',layer=Layer.ABILITY,sublayer='6',
            timestamp=engine._next_zone_timestamp(),operations=(ContinuousOperation('remove_all_abilities'),),
            origin=ContinuousEffectOrigin.RESOLUTION,duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            locked_objects=(ContinuousObjectIdentity(aura.object_id,session.state.cards[aura.object_id].logical_object_id),))
        commit_continuous_effect(session.state,effect);engine._stabilize()
        self.assertEqual('A',session.state.cards[body.object_id].controller)
        self.assertEqual(body.object_id,session.state.cards[aura.object_id].attached_to)
        self.assertEqual('battlefield',session.state.cards[aura.object_id].zone)

    def test_phased_out_recipient_keeps_control_history_and_relation(self):
        session=self.session(303008);engine=session.engine
        body=self.add(engine,'Generic Bound Body',seat='B');aura=self.add(engine,'Mind Control',zone='hand')
        self.ready(session,aura,{'U':2,'C':3});self.cast(session,aura,body)
        acquired=session.state.cards[body.object_id].acquired_control_timestamp
        session.state.cards[body.object_id].phased_out=True;session.state.cards[aura.object_id].phased_out=True
        engine._stabilize()
        self.assertEqual('A',session.state.cards[body.object_id].controller)
        self.assertEqual(acquired,session.state.cards[body.object_id].acquired_control_timestamp)
        session.state.cards[body.object_id].phased_out=False;session.state.cards[aura.object_id].phased_out=False
        engine._stabilize()
        self.assertEqual('A',session.state.cards[body.object_id].controller)
        self.assertEqual(acquired,session.state.cards[body.object_id].acquired_control_timestamp)

    def test_constructed_aura_with_unsupported_sibling_stays_out_of_runtime(self):
        original=self.db.lookup('Take Possession')
        c=replace(original, oracle_id='fixture-control-aura-variable-ward',
            name='Generic Variable Ward Control Aura', oracle_text=original.oracle_text+'\nWard {X}',
            keywords=(*original.keywords,'Ward'))
        ir=compile_oracle_card(c,capability_registry=self.registry,capability_profile='commander_review')
        self.assertNotEqual('exact',ir.status)
        self.assertTrue(any(n.exact and n.handlers and n.handlers[0].get('handler_id')=='continuous.control.attached-source.v1' for f in ir.faces for n in f.nodes))
        program=compile_best_available_card_program(self.db,c,semantic_registry=SemanticRegistry(),capability_registry=self.registry,capability_profile='commander_review')
        self.assertFalse(bind_card_program_runtime(program,capability_registry=self.registry,profile='commander_review')['strict_capability_ready'])

    def test_original_split_second_aura_has_whole_admission_and_actual_control_replay(self):
        c=self.db.lookup('Take Possession')
        ir=compile_oracle_card(c,capability_registry=self.registry,capability_profile='commander_review')
        self.assertEqual('exact',ir.status,ir.material_residuals)
        program=compile_best_available_card_program(self.db,c,semantic_registry=SemanticRegistry(),
            capability_registry=self.registry,capability_profile='commander_review')
        self.assertTrue(bind_card_program_runtime(program,capability_registry=self.registry,
            profile='commander_review')['strict_capability_ready'])
        session=self.session(303020);engine=session.engine
        body=self.add(engine,'Generic Bound Body',seat='B')
        aura=self.add(engine,'Take Possession',zone='hand')
        action=self.ready(session,aura,{'U':2,'C':5});self.checkpoint(session)
        before=authoritative_state_hash(session.state)
        denied=session.act('pilot:B',{'action_id':action['id'],'targets':[body.ref],'pay':'auto'})
        self.assertFalse(denied.ok);self.assertEqual(before,authoritative_state_hash(session.state))
        self.cast(session,aura,body)
        current=session.state.cards[body.object_id]
        self.assertEqual(('B','A'),(current.owner,current.controller))
        self.assertEqual(body.object_id,session.state.cards[aura.object_id].attached_to)
        self.replay(session,load=True)

    def test_original_gift_aura_replacement_siblings_reject_whole_runtime_admission(self):
        from high_risk_interaction_support import CONDITIONAL_DRAW_STEP_REPLACEMENT, _observed_piece_ids
        from quorune.compiler.unlock_frontier import analyze_card_unlocks
        record=self.db.lookup('Kitnap')
        ir=compile_oracle_card(record,capability_registry=self.registry,capability_profile='commander_review')
        program=compile_best_available_card_program(self.db,record,semantic_registry=SemanticRegistry(),capability_registry=self.registry,capability_profile='commander_review')
        row=analyze_card_unlocks(ir,program=program,program_error=None,capabilities=self.registry,profile='commander_review')
        observed=_observed_piece_ids(row)
        self.assertLessEqual({'capability.continuous.control.attached_source',
            'capability.casting.additional_cost.gift_card_spell',
            'residual.target_or_choice.conditional-effect'},observed)
        self.assertNotIn('residual.continuous_layer.continuous-effect-layers-and-dependencies',observed)
        self.assertEqual('residual',row['card_program_status']);self.assertIsNone(row['hard_construction_failure'])
        binding=bind_card_program_runtime(program,capability_registry=self.registry,profile='commander_review')
        self.assertFalse(binding['strict_capability_ready']);self.assertFalse(binding['compatible_ready'])
        self.assertIn('trust_basis:unresolved',binding['blockers'])
        # Keep the replacement boundary explicit after Gift stopped being
        # mislabeled as a replacement residual by the classifier.
        from dataclasses import replace
        boundary=replace(record,name='Generic Attached Control Replacement Boundary',
            oracle_id='fixture:attached-control-replacement',
            oracle_text=f'Enchant creature\nYou control enchanted creature.\n{CONDITIONAL_DRAW_STEP_REPLACEMENT}')
        ir=compile_oracle_card(boundary,capability_registry=self.registry,capability_profile='commander_review')
        program=compile_best_available_card_program(self.db,boundary,semantic_registry=SemanticRegistry(),capability_registry=self.registry,capability_profile='commander_review')
        row=analyze_card_unlocks(ir,program=program,program_error=None,capabilities=self.registry,profile='commander_review')
        self.assertLessEqual({'capability.continuous.control.attached_source','residual.replacement.replacement-applicability',
            'residual.replacement.self-replacement-and-prevention-ordering'},_observed_piece_ids(row))
        self.assertEqual('residual',row['card_program_status']);self.assertIsNone(row['hard_construction_failure'])
        binding=bind_card_program_runtime(program,capability_registry=self.registry,profile='commander_review')
        self.assertFalse(binding['strict_capability_ready']);self.assertFalse(binding['compatible_ready'])
        self.assertIn('trust_basis:unresolved',binding['blockers'])

    def test_departing_aura_owner_restores_recipient_in_surviving_game(self):
        session=self.session(303009);engine=session.engine
        body=self.add(engine,'Generic Bound Body',seat='B');aura=self.add(engine,'Mind Control',zone='hand')
        self.ready(session,aura,{'U':2,'C':3});self.checkpoint(session);self.cast(session,aura,body)
        self.assertEqual('A',session.state.cards[body.object_id].controller)
        result=session.act('pilot:A',{'action_id':'concede','choices':{'confirm_concede':True}});self.assertTrue(result.ok,result.summary)
        self.assertEqual('B',session.state.cards[body.object_id].controller)
        self.assertEqual('outside',session.state.cards[aura.object_id].zone)
        self.assertEqual(['B','C','D'],engine.active_seats);self.replay(session)

    def test_actual_recipient_blink_returns_under_printed_controller_without_old_control(self):
        session=self.session(303006);engine=session.engine
        body=self.add(engine,'Generic Bound Body',seat='B')
        aura=self.add(engine,'Mind Control',zone='hand')
        blink=self.add(engine,'Cloudshift',zone='hand')
        self.ready(session,aura,{'U':2,'W':1,'C':8});self.checkpoint(session)
        self.cast(session,aura,body);identity=session.state.cards[body.object_id].logical_object_id
        self.cast(session,blink,body)
        self.assertNotEqual(identity,session.state.cards[body.object_id].logical_object_id)
        self.assertEqual('A',session.state.cards[body.object_id].controller)
        self.assertFalse(any(e.effect_id=='control-origin:'+session.state.cards[body.object_id].logical_object_id for e in session.state.continuous_effects))
        self.assertEqual('graveyard',session.state.cards[aura.object_id].zone)
        self.replay(session)


class TypedAttachedControlTests(SelectedCatalogFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        finish_native_database(cls, resolve_pinned_card_db(), deck_name="Typed Aura control")

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def setUp(self):
        self.assertTrue(self.db.path.samefile(resolve_pinned_card_db()))

    def test_artifact_creature_control_has_two_exact_clauses(self):
        card = self.db.lookup("Domineer", fuzzy=False)
        self.assertEqual("ca283839-864f-4252-8452-480e3ba29b20", card.oracle_id)
        self.assertEqual("{1}{U}{U}", card.mana_cost)
        self.assertEqual("Enchant artifact creature\nYou control enchanted artifact creature.", card.oracle_text)
        self.assertTrue(any("must be both an artifact and a creature" in r.comment for r in self.db.rulings(card)))
        options = dict(capability_registry=self.registry, capability_profile="commander_review")
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        enchant, control = ir.faces[0].nodes
        self.assertEqual(card.oracle_text.splitlines(), [
            card.oracle_text[node.span.start:node.span.end] for node in (enchant, control)
        ])
        self.assertEqual(AttachedControlSpec().to_descriptor(), dict(control.handlers[0]))
        self.assertIn("continuous.control.attached_source", control.capability_dependencies)
        for suffix in ("artifact or creature.", "artifact creature until end of turn."):
            changed = replace(card, oracle_text="Enchant artifact creature\nYou control enchanted " + suffix)
            self.assertNotEqual("exact", compile_oracle_card(changed, **options).status)

    def test_artifact_creature_control_requires_both_types_and_the_attached_source(self):
        game = self.session(303021)
        aura = self.add(game.engine, "Domineer", zone="hand")
        body = self.add(game.engine, "Memnite", seat="B")
        other = self.add(game.engine, "Memnite", seat="C", ref="other-artifact-creature")
        artifact = self.add(game.engine, "Sol Ring", seat="B")
        creature = self.add(game.engine, "Grizzly Bears", seat="C")
        removal = self.add(game.engine, "Disenchant", zone="hand")
        second = self.add(game.engine, "Disenchant", zone="hand", ref="second-removal")
        private = self.add(game.engine, "Unsummon", seat="D", zone="hand", ref="unseen-response")
        scenario.prepare_checkpoint(self, game, aura, mana={"C": 3, "U": 2, "W": 2})
        programs = game.engine.semantics.programs_for_oracle(aura.oracle_id)
        self.assertTrue(programs)
        self.assertTrue(all(game.engine.semantic_program_is_current_trusted(p) for p in programs))
        offer = self.action(game, "A", aura)
        self.assertEqual({body.ref, other.ref}, set(offer["target_schema"]["legal_refs"]))
        before = authoritative_state_hash(game.state)
        for pilot, target in (("B", body), ("A", creature), ("A", artifact)):
            scenario.rejected_action(self, game.act, "pilot:" + pilot, {
                "action_id": offer["id"], "targets": [target.ref], "pay": "auto",
            })
            self.assertEqual(before, authoritative_state_hash(game.state))
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": offer["id"], "targets": [body.ref], "pay": "manual", "payment": {"C": 1, "U": 2},
        })
        self.assertEqual(4, sum(game.state.players["A"].mana_pool.values()))
        self.assertEqual("B", game.state.cards[body.object_id].controller)
        self.assertEqual("stack", game.state.cards[aura.object_id].zone)
        self.assertIsNone(self.resolve(game))
        attached = game.state.cards[aura.object_id]
        self.assertEqual(("battlefield", body.object_id), (attached.zone, attached.attached_to))
        current = game.state.cards[body.object_id]
        self.assertEqual(("A", "B"), (current.controller, current.owner))
        self.assertEqual("C", game.state.cards[other.object_id].controller)
        for seat in "ABC":
            self.assertNotIn(private.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        game = self.replay(game, load=True)
        # Destroying an unrelated artifact cannot terminate this Aura's effect.
        self.cast_for(game, "A", removal, [artifact.ref], reserve={"W": 1})
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[artifact.object_id].zone)
        self.assertEqual("A", game.state.cards[body.object_id].controller)
        self.cast_for(game, "A", second, [game.state.cards[aura.object_id].ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
        self.assertEqual("B", game.state.cards[body.object_id].controller)
        self.replay(game, load=True)

    def test_artifact_creature_control_rechecks_target_before_attachment(self):
        game = self.session(303022)
        aura = self.add(game.engine, "Domineer", zone="hand")
        body = self.add(game.engine, "Memnite", seat="B")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        scenario.prepare_checkpoint(self, game, aura, mana={"C": 1, "U": 2})
        self.cast_for(game, "A", aura, [body.ref])
        self.cast_for(game, "B", bounce, [body.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[body.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
        self.assertIsNone(game.state.cards[aura.object_id].attached_to)
        self.replay(game, load=True)

    def test_artifact_creature_control_ends_on_loss_of_either_type_at_cleanup(self):
        from optional_result_followup_fixture import OptionalResultFollowupFixture

        for index, lost in enumerate(("artifact", "creature")):
            with self.subTest(lost=lost):
                game = self.session(303023 + index)
                aura = self.add(game.engine, "Domineer", zone="hand")
                bear = self.add(game.engine, "Grizzly Bears", seat="B")
                source = self.add(game.engine, "Liquimetal Coating" if lost == "artifact" else "Sky Skiff", seat="B")
                target = bear if lost == "artifact" else source
                payment = {"targets": [bear.ref], "pay": "auto"} if lost == "artifact" else {"cost_cards": [bear.ref]}
                scenario.prepare_checkpoint(self, game, aura, source, mana={"C": 1, "U": 2})
                self.priority(game, "B")
                actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                activation, = (row for row in actions if row["id"].startswith("activate:" + source.ref + ":"))
                scenario.accepted_action(self, game.act, "pilot:B", {"action_id": activation["id"], **payment})
                self.assertIsNone(self.resolve(game))
                current = game.state.cards[target.object_id]
                types = game.engine._effective_type_parts(current)[0]
                self.assertEqual({"artifact", "creature"}, types)
                self.cast_for(game, "A", aura, [target.ref])
                self.assertIsNone(self.resolve(game))
                self.assertEqual("A", game.state.cards[target.object_id].controller)
                self.assertEqual(target.object_id, game.state.cards[aura.object_id].attached_to)
                OptionalResultFollowupFixture.finish_turn(self, game)
                current = game.state.cards[target.object_id]
                self.assertEqual(("battlefield", "B"), (current.zone, current.controller))
                remaining = game.engine._effective_type_parts(current)[0]
                self.assertEqual({"artifact", "creature"} - {lost}, remaining)
                self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
                self.assertIsNone(game.state.cards[aura.object_id].attached_to)
                self.replay(game, load=True)


if __name__=='__main__':unittest.main()
