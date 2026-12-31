"""CR611.3/613.4c: each recipient's current qualification gates one fixed bonus."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quorune.compiler.static_recipient_qualifiers import qualified_public_query, recipient_qualified_static_handler
from quorune.compiler.public_state_queries import fixed_battlefield_query_subject, fixed_public_state_condition
from quorune.object_predicate import ObjectQuerySpec, ObjectQueryError, object_query_capabilities
from quorune.object_query import ObjectQueryResult, object_matches_query
from quorune.battlefield_mana_value_query import PERMANENT_MANA_VALUE_QUERY_CAPABILITY
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
import test_target_recipient_results as recipients
from native_database_fixture import native_database_teardown


class StaticRecipientQualifierModelTests(unittest.TestCase):
    def test_named_counter_minima_keep_controller_and_fixed_not_per_counter_semantics(self):
        for phrase,count in [('Each creature you control with a level counter on it',1),
                ('creature with three or more level counters on it you control',3)]:
            relation,query,exclude=fixed_battlefield_query_subject(phrase)
            self.assertEqual('source_controller',relation);self.assertFalse(exclude)
            self.assertEqual(('creature',),query.types_all)
            self.assertEqual('level',query.state_predicate.counter_name)
            self.assertEqual(count,query.state_predicate.minimum_counter_count)
        for phrase in ['creatures you control with two level counters on it',
                'creatures you control with zero level counters on it',
                'creatures you control with a level counter on the chosen creature']:
            self.assertIsNone(qualified_public_query(phrase,compile_base=fixed_battlefield_query_subject))

    def test_permanent_mana_value_bounds_have_an_explicit_new_wire_shape(self):
        _relation,query,_exclude=fixed_battlefield_query_subject('Creatures you control with mana value 3 or less')
        self.assertEqual(3,query.permanent_mana_value_max)
        wire=query.to_dict();self.assertIn('permanent_mana_value_max',wire);self.assertNotIn('mana_value_max',wire)
        self.assertEqual(query,ObjectQuerySpec.from_dict(wire))
        self.assertIn(PERMANENT_MANA_VALUE_QUERY_CAPABILITY,object_query_capabilities(wire))
        for value in [True,-1,21,None]:
            with self.assertRaises(ObjectQueryError):ObjectQuerySpec.from_dict({**wire,'permanent_mana_value_max':value})
        with self.assertRaises(ObjectQueryError):ObjectQuerySpec.from_dict({**wire,'zones':['hand']})
        old=ObjectQuerySpec(zones=('graveyard',),token=False,mana_value_max=3)
        self.assertIn('mana_value_max',old.to_dict());self.assertNotIn('permanent_mana_value_max',old.to_dict())
        self.assertEqual(old.to_dict(),ObjectQuerySpec.from_dict(old.to_dict()).to_dict())

    def test_recipient_conditions_are_permanent_sets_not_conditions_on_the_source(self):
        land=recipient_qualified_static_handler("Each land gets +2/+2 as long as it's a creature.")
        query=ObjectQuerySpec.from_dict(land[1]['condition']['predicate'])
        self.assertEqual(('creature','land'),query.types_all);self.assertEqual('any',land[1]['condition']['target_controller'])
        idle=recipient_qualified_static_handler("Each untapped creature you control gets +0/+2 as long as it's not attacking.")
        query=ObjectQuerySpec.from_dict(idle[1]['condition']['predicate'])
        self.assertIs(query.state_predicate.tapped,False);self.assertIs(query.state_predicate.attacking,False)
        for text in ["Each land gets +2/+2 as long as it's a creature or an artifact.",
                "Each untapped creature you control gets +0/+2 as long as another creature isn't attacking."]:
            self.assertIsNone(recipient_qualified_static_handler(text))

    def test_negative_source_combat_condition_requires_neither_attacking_nor_blocking(self):
        condition=fixed_public_state_condition("it isn't attacking or blocking",source_name='Generic Pilot')
        self.assertIs(condition.predicate.state_predicate.attacking,False)
        self.assertIs(condition.predicate.state_predicate.blocking,False)
        self.assertIsNone(fixed_public_state_condition("it isn't attacking or blocking another creature",source_name='Generic Pilot'))

    def test_counter_mana_value_and_combat_predicates_match_current_public_facts(self):
        row=ObjectQueryResult('body','body-ref','Generic Body','A','A','battlefield',types=('creature',),
            counters={'level':3},mana_value=3)
        for phrase,changes in [('creatures with three or more level counters on it',{'counters':{'level':2}}),
                ('creatures with mana value 3 or less',{'mana_value':4})]:
            _,query,_=fixed_battlefield_query_subject(phrase)
            self.assertTrue(object_matches_query(row,query))
            self.assertFalse(object_matches_query(replace(row,**changes),query))
        idle=recipient_qualified_static_handler("Each untapped creature you control gets +0/+2 as long as it's not attacking.")
        query=ObjectQuerySpec.from_dict(idle[1]['condition']['predicate'])
        self.assertTrue(object_matches_query(replace(row,blocking=True),query))
        self.assertFalse(object_matches_query(replace(row,attacking=True),query))
        self.assertFalse(object_matches_query(replace(row,tapped=True),query))

    def test_missing_one_negative_combat_term_mutant_is_killed(self):
        from quorune.compiler import static_recipient_qualifiers as owner
        original=owner.negative_source_combat_condition
        def witness():
            condition=fixed_public_state_condition("it isn't attacking or blocking",source_name='Generic Pilot')
            row=ObjectQueryResult('body','body-ref','Generic Pilot','A','A','battlefield',types=('creature',),blocking=True)
            self.assertFalse(object_matches_query(row,condition.predicate))
        witness()
        def omitted(text,*,source_name):
            condition=original(text,source_name=source_name)
            return replace(condition,predicate=replace(condition.predicate,
                state_predicate=replace(condition.predicate.state_predicate,blocking=None)))
        with patch.object(owner,'negative_source_combat_condition',side_effect=omitted),self.assertRaises(AssertionError):witness()


class StaticRecipientQualifierCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'static-qualification-compiler.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/static-recipient-qualifier-cards.json'],path)
        cls.db=CardDatabase(path)

    tearDownClass = native_database_teardown()

    def test_complete_original_static_clauses_keep_source_spans_and_all_siblings(self):
        registry=load_default_capability_registry()
        for name in ['Time of Heroes',"Champion's Drake",'Hero of the Dunes','Earth Surge','Intrepid Ace','Arcades Sabboth']:
            with self.subTest(name=name):
                card=self.db.lookup(name,fuzzy=False);ir=compile_oracle_card(card,capability_registry=registry,capability_profile='commander_review')
                self.assertEqual('exact',ir.status,ir.material_residuals)
                for face in ir.faces:
                    for node in face.nodes:
                        self.assertEqual(node.text,card.oracle_text[node.span.start:node.span.end])

    def test_all_six_whole_originals_admit_through_normal_registration(self):
        from quorune.oracle_ir import register_generated_programs
        from quorune.semantics import SemanticRegistry
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        registry=load_default_capability_registry();semantics=SemanticRegistry()
        cards=[self.db.lookup(name,fuzzy=False) for name in ['Time of Heroes',"Champion's Drake",'Hero of the Dunes','Earth Surge','Intrepid Ace','Arcades Sabboth']]
        register_generated_programs(self.db,semantics,cards,trust_level='provisional',capability_registry=registry,
            capability_profile='commander_review',promote_exact_runtime_handlers=True,promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,promote_exact_capability_declarations=True)
        for card in cards:
            program=compile_best_available_card_program(self.db,card,semantic_registry=semantics,capability_registry=registry,capability_profile='commander_review')
            bound=bind_card_program_runtime(program,capability_registry=registry,profile='commander_review')
            self.assertTrue(bound['strict_capability_ready'],(card.name,bound['blockers']))
            self.assertEqual('capability_closed',bound['trust_basis'])

    def test_verified_permanent_mana_value_authority_withdrawal_rejects_hero(self):
        from copy import deepcopy
        from capability_evidence_support import build_verified_capability_registry
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        changed=deepcopy(raw);next(r for r in changed['capabilities'] if r['id']==PERMANENT_MANA_VALUE_QUERY_CAPABILITY).update(status='blocked',blockers=['public permanent mana-value authority withdrawn'])
        registry = build_verified_capability_registry(changed)
        hero=self.db.lookup('Hero of the Dunes',fuzzy=False)
        self.assertNotEqual('exact',compile_oracle_card(hero,capability_registry=registry,capability_profile='commander_review').status)

    def test_unrepresented_recipient_antecedents_and_comparisons_stay_residual(self):
        from test_qualified_zone_event_queries import query_record
        registry=load_default_capability_registry()
        for text in ['Creatures you control with mana value X or less get +1/+0.',
                'Each creature you control with exactly two level counters on it gets +2/+2.',
                "Each land gets +2/+2 as long as another land is a creature.",
                "Each untapped creature you control gets +0/+2 as long as it's not attacking you."]:
            self.assertNotEqual('exact',compile_oracle_card(query_record(text),capability_registry=registry,capability_profile='commander_review').status)


class StaticRecipientQualifierNativeTests(InheritedNativeFixture,unittest.TestCase):
    reject=recipients.TargetRecipientNativeTests.reject
    finish=recipients.TargetRecipientNativeTests.finish

    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'static-recipient-qualifications.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/static-recipient-qualifier-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Static qualifications',[DeckEntry('Sliver Hivelord',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Sliver Hivelord'])

    def stats(self,s,card):
        return tuple(s.engine._numeric_stat(card.object_id,stat) for stat in ('power','toughness'))

    def activate(self,s,seat,card,*,targets=(),ability=None):
        self.priority(s,seat)
        abilities=s.engine._activated_abilities(s.state.cards[card.object_id])
        selected=ability or abilities[0]
        command={'action_id':'activate:'+card.ref+':'+selected.ability_id,'targets':list(targets),'pay':'auto'}
        self.reject(s,'D',command)
        result=s.act('pilot:'+seat,command);self.assertTrue(result.ok,result.summary)

    def test_actual_level_counters_enable_fixed_bonuses_without_multiplying_and_removal_ends_them(self):
        s=self.session(1116220);anthem=self.add(s.engine,'Time of Heroes',zone='hand')
        drake=self.add(s.engine,"Champion's Drake",zone='hand');student=self.add(s.engine,'Student of Warfare')
        bear=self.add(s.engine,'Grizzly Bears');bear.counters['level']=1
        opposing=self.add(s.engine,'Student of Warfare',seat='B',ref='opposing-leveler');opposing.counters['level']=3
        hexmage=self.add(s.engine,'Vampire Hexmage',seat='B')
        private=self.add(s.engine,'Counterspell',seat='C',zone='hand',ref='hidden-level-witness-C')
        scenario.prepare_checkpoint(self, s, anthem, drake, student, mana={'C':3,'W':6,'U':1})
        self.cast(s,'A',anthem);self.assertIsNone(self.resolve(s));self.cast(s,'A',drake);self.assertIsNone(self.resolve(s))
        self.assertEqual((1,1),self.stats(s,drake));self.assertEqual((4,4),self.stats(s,bear))
        for level in range(1,4):
            ability=next(a for a in s.engine._activated_abilities(student) if 'level counter' in a.effect_text)
            self.activate(s,'A',student,ability=ability);self.assertIsNone(self.resolve(s))
            self.assertEqual(level,s.state.cards[student.object_id].counters['level'])
            self.assertEqual((4,4) if level==3 else (1,1),self.stats(s,drake))
            self.assertEqual((3,3) if level==1 else (5,5),self.stats(s,student))
            self.assertEqual((4,4),self.stats(s,bear))
        self.replay(s,load=True)
        self.activate(s,'B',hexmage,targets=[student.ref]);self.assertIsNone(self.resolve(s))
        self.assertEqual((1,1),self.stats(s,drake));self.assertEqual((1,1),self.stats(s,student))
        self.assertEqual((4,4),self.stats(s,bear));self.finish(s,private)

    def hero_witness(self,seed,*,lifecycle=False):
        s=self.session(seed);hero=self.add(s.engine,'Hero of the Dunes',zone='hand')
        artifact=self.add(s.engine,'Sol Ring',zone='graveyard');bear=self.add(s.engine,'Grizzly Bears')
        big=self.add(s.engine,'Colossal Dreadmaw');opposing=self.add(s.engine,'Grizzly Bears',seat='B',ref='opposing-hero-body')
        donate=self.add(s.engine,'Donate',zone='hand');alarm=self.add(s.engine,'Raise the Alarm',zone='hand')
        private=self.add(s.engine,'Counterspell',seat='C',zone='hand',ref='hidden-hero-witness-C')
        self.assert_closed(s,hero);self.prepare(s,mana={'C':7,'W':3,'B':1,'U':1});self.checkpoint(s)
        self.cast_for(s,'A',hero,reserve={'W':1,'U':1});self.resolve_top(s);self.target(s,'A',[artifact.ref]);self.assertIsNone(self.resolve(s))
        self.assertEqual('battlefield',s.state.cards[artifact.object_id].zone)
        self.assertEqual((3,2),self.stats(s,bear));self.assertEqual((6,6),self.stats(s,big))
        self.assertEqual((3,2),self.stats(s,hero));self.assertEqual((2,2),self.stats(s,opposing))
        if lifecycle:
            self.cast_for(s,'A',alarm,reserve={'U':1});self.assertIsNone(self.resolve(s))
            tokens=[c for c in s.state.cards.values() if c.is_token and c.zone=='battlefield']
            self.assertEqual(2,len(tokens))
            for token in tokens:self.assertEqual((2,1),self.stats(s,token))
            self.cast(s,'A',donate,["B",hero.ref]);self.assertIsNone(self.resolve(s))
            self.assertEqual((2,2),self.stats(s,bear));self.assertEqual((3,2),self.stats(s,opposing))
            for token in tokens:self.assertEqual((1,1),self.stats(s,token))
        self.finish(s,private)

    def test_actual_hero_returns_an_artifact_and_uses_live_mana_value_control_and_zero_cost_tokens(self):
        self.hero_witness(1116230,lifecycle=True)

    def test_fresh_actual_hero_kills_missing_mana_value_filter_mutant(self):
        self.hero_witness(1116231)
        with patch('quorune.object_query.permanent_mana_value_matches',return_value=True),self.assertRaises(AssertionError):
            self.hero_witness(1116232)

    def test_actual_hero_requires_independent_permanent_mana_value_runtime_authority(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        s=self.session(1116233);hero=self.add(s.engine,'Hero of the Dunes');self.assert_closed(s,hero)
        programs=[p for p in s.engine.semantics.programs_for_oracle(hero.oracle_id) if PERMANENT_MANA_VALUE_QUERY_CAPABILITY in p.capability_dependencies]
        self.assertTrue(programs)
        for program in programs:
            deps=tuple(c for c in program.capability_dependencies if c!=PERMANENT_MANA_VALUE_QUERY_CAPABILITY)
            changed=replace(program,capability_dependencies=deps,capability_closure=self.registry.closure(deps,profile='commander_review').to_dict())
            result=bind_semantic_program_runtime(changed,capability_registry=self.registry,profile='commander_review')
            self.assertFalse(result['strict'])
            self.assertIn('capability:undeclared_runtime_dependency:'+PERMANENT_MANA_VALUE_QUERY_CAPABILITY,result['blockers'])

    def test_actual_earth_surge_only_bonuses_current_land_creatures_for_all_players(self):
        s=self.session(1116240);source=self.add(s.engine,'Earth Surge',zone='hand')
        a=self.add(s.engine,'Dryad Arbor');b=self.add(s.engine,'Dryad Arbor',seat='B',ref='opposing-dryad')
        plain=self.add(s.engine,'Forest');bear=self.add(s.engine,'Grizzly Bears')
        factory=self.add(s.engine,"Mishra's Factory");destroy=self.add(s.engine,'Disenchant',seat='B',zone='hand')
        private=self.add(s.engine,'Counterspell',seat='C',zone='hand',ref='hidden-earth-witness-C')
        self.assert_closed(s,source);self.prepare(s,mana={'C':4,'G':1});s.state.players['B'].mana_pool.update({'C':1,'W':1});self.checkpoint(s)
        self.cast(s,'A',source);self.assertIsNone(self.resolve(s))
        self.assertEqual((3,3),self.stats(s,a));self.assertEqual((3,3),self.stats(s,b));self.assertEqual((2,2),self.stats(s,bear))
        self.assertNotIn('creature',s.engine._type_parts(s.engine._effective_card_data(plain)['type_line'])[0])
        ability=next(a for a in s.engine._activated_abilities(factory) if 'becomes' in a.effect_text)
        self.activate(s,'A',factory,ability=ability);self.assertIsNone(self.resolve(s));self.assertEqual((4,4),self.stats(s,factory))
        self.cast(s,'B',destroy,[source.ref]);self.assertIsNone(self.resolve(s))
        self.assertEqual((1,1),self.stats(s,a));self.assertEqual((1,1),self.stats(s,b));self.assertEqual((2,2),self.stats(s,factory))
        self.finish(s,private)

    def test_actual_intrepid_ace_keeps_tapped_idle_bonus_and_loses_attack_bonus_until_combat_ends(self):
        s=self.session(1116250);source=self.add(s.engine,'Intrepid Ace',zone='hand')
        idle=self.add(s.engine,'Intrepid Ace',ref='tapped-idle-ace');idle.tapped=True
        blocker=self.add(s.engine,'Wall of Omens',seat='B');self.add(s.engine,'Fervor')
        private=self.add(s.engine,'Counterspell',seat='C',zone='hand',ref='hidden-ace-witness-C')
        self.assert_closed(s,source);self.prepare(s,mana={'R':1});self.checkpoint(s)
        self.cast(s,'A',source);self.assertIsNone(self.resolve(s));self.assertEqual((4,1),self.stats(s,source));self.assertEqual((4,1),self.stats(s,idle))
        self.attack(s,[(source,'B')]);self.assertEqual((2,1),self.stats(s,source))
        self.until(s,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='combat.blockers')
        result=s.act('pilot:B',{'action_id':'block','blocks':{blocker.ref:[source.ref]}});self.assertTrue(result.ok,result.summary)
        self.until(s,lambda s:s.state.phase_index>=9)
        self.assertEqual((4,1),self.stats(s,source));self.finish(s,private)

    def test_actual_arcades_untapped_attacker_loses_bonus_and_ordinary_activation_remains(self):
        s=self.session(1116260);source=self.add(s.engine,'Arcades Sabboth',zone='hand')
        angel=self.add(s.engine,'Serra Angel');self.add(s.engine,'Fervor')
        tapped=self.add(s.engine,'Grizzly Bears');tapped.tapped=True
        opposing=self.add(s.engine,'Grizzly Bears',seat='B',ref='opposing-arcades-body')
        private=self.add(s.engine,'Counterspell',seat='C',zone='hand',ref='hidden-arcades-witness-C')
        self.assert_closed(s,source);self.prepare(s,mana={'C':2,'G':2,'W':3,'U':2});self.checkpoint(s)
        self.cast_for(s,'A',source,reserve={'W':1});self.assertIsNone(self.resolve(s));self.assertEqual((7,9),self.stats(s,source))
        self.assertEqual((4,6),self.stats(s,angel));self.assertEqual((2,2),self.stats(s,tapped));self.assertEqual((2,2),self.stats(s,opposing))
        self.activate(s,'A',source);self.assertIsNone(self.resolve(s));self.assertEqual((7,10),self.stats(s,source))
        self.attack(s,[(angel,'B')]);self.assertFalse(s.state.cards[angel.object_id].tapped)
        self.assertEqual((4,4),self.stats(s,angel));self.assertEqual((7,10),self.stats(s,source));self.finish(s,private)

    def test_actual_blockers_keep_arcades_bonus_and_lose_intrepid_idle_power(self):
        s=self.session(1116261);source=self.add(s.engine,'Arcades Sabboth')
        ace=self.add(s.engine,'Intrepid Ace');wall=self.add(s.engine,'Wall of Omens')
        first=self.add(s.engine,'Grizzly Bears',seat='B',ref='first-block-witness-bear')
        second=self.add(s.engine,'Grizzly Bears',seat='B',ref='second-block-witness-bear');self.add(s.engine,'Fervor',seat='B')
        private=self.add(s.engine,'Counterspell',seat='C',zone='hand',ref='hidden-block-witness-C')
        scenario.prepare_checkpoint(self, s, source, ace, actor='B', active='B')
        self.assertEqual((4,3),self.stats(s,ace));self.assertEqual((0,6),self.stats(s,wall))
        self.until(s,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='combat.attackers')
        result=s.act('pilot:B',{'action_id':'attack','attackers':{first.ref:'A',second.ref:'A'}});self.assertTrue(result.ok,result.summary)
        self.until(s,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='combat.blockers')
        command={'action_id':'block','blocks':{ace.ref:[first.ref],wall.ref:[second.ref]}}
        self.reject(s,'D',command);result=s.act('pilot:A',command);self.assertTrue(result.ok,result.summary)
        self.assertEqual((2,3),self.stats(s,ace));self.assertEqual((0,6),self.stats(s,wall))
        self.replay(s,load=True);self.until(s,lambda s:s.state.phase_index>=9)
        self.assertEqual((4,3),self.stats(s,ace));self.assertEqual((0,6),self.stats(s,wall));self.finish(s,private)

    def test_actual_arcades_upkeep_payment_and_sacrifice_keep_the_static_lifetime(self):
        from quorune.engine import TURN_STEPS
        for pay in (False,True):
            with self.subTest(pay=pay):
                s=self.session(1116270+pay);source=self.add(s.engine,'Arcades Sabboth');bear=self.add(s.engine,'Grizzly Bears')
                for name in ['Forest','Island','Generic Bound Plains']:self.add(s.engine,name,ref='upkeep-'+name)
                private=self.add(s.engine,'Counterspell',seat='C',zone='hand',ref='hidden-upkeep-witness-C')
                self.assert_closed(s,source);self.prepare(s,actor='D',active='D')
                s.engine.permissions.invalidate_current();s.state.pending_decision=None;s.state.last_normal_turn_player='D'
                if s.state.current_turn is not None:s.state.current_turn=replace(s.state.current_turn,player='D')
                s.state.phase_index=len(TURN_STEPS)-2;s.state.phase,s.state.step=TURN_STEPS[s.state.phase_index]
                s.engine._grant_priority('D');s.engine.pump();self.checkpoint(s)
                for _ in range(100):
                    s.engine.pump();decision=s.state.pending_decision
                    if s.state.active_player=='A' and s.state.step=='upkeep' and s.state.stack and decision is not None and decision.kind=='priority':break
                    principal=s.pending_principals()[0]
                    if decision.kind=='priority':command={'action_id':'pass'}
                    elif decision.kind=='cleanup.discard':
                        ctx=s.packet(principal,full=True)['decision']['ctx'];command={'action_id':'discard','cards':[row['id'] for row in ctx['hand'][:ctx['count']]]}
                    else:self.fail('Unexpected turn decision: '+decision.kind)
                    result=s.act(principal,command);self.assertTrue(result.ok,result.summary)
                else:self.fail('Actual next upkeep was not reached')
                self.assertEqual((2,4),self.stats(s,bear));decision=self.resolve(s);self.assertEqual('semantic.choice',decision.kind)
                self.replay(s,load=True);command={'action_id':'choose','pay':pay};self.reject(s,'B',command)
                result=s.act('pilot:A',command);self.assertTrue(result.ok,result.summary);self.assertIsNone(self.resolve(s))
                self.assertEqual('battlefield' if pay else 'graveyard',s.state.cards[source.object_id].zone)
                self.assertEqual((2,4) if pay else (2,2),self.stats(s,bear));self.finish(s,private)


_QUALIFIED_GRANT_FIXTURE = {
    "schema_version": 1,
    "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
    "cards": [
        {
            "oracle_id": "b3c5b7b6-8002-41f2-87fc-1ed7f9e103ee",
            "name": "That Which Was Taken",
            "mana_cost": "{5}",
            "type_line": "Legendary Artifact",
            "oracle_text": (
                "{4}, {T}: Put a divinity counter on target permanent other than That Which Was "
                "Taken.\nEach permanent with a divinity counter on it has indestructible."
            ),
            "power": None,
            "toughness": None,
            "loyalty": None,
            "defense": None,
            "layout": "normal",
            "released_at": "2005-02-04",
            "colors": [],
            "color_identity": [],
            "keywords": [],
            "produced_mana": [],
            "legalities": {
                "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal",
                "competitivebrawl": "not_legal", "duel": "legal", "future": "not_legal",
                "gladiator": "not_legal", "historic": "not_legal", "legacy": "legal",
                "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "not_legal", "paupercommander": "not_legal", "penny": "legal",
                "pioneer": "not_legal", "predh": "legal", "premodern": "not_legal",
                "standard": "not_legal", "standardbrawl": "not_legal", "timeless": "not_legal",
                "tlr": "not_legal", "vintage": "legal",
            },
            "faces": [],
            "cmc": 5.0,
        },
        {
            "oracle_id": "7083dedd-b246-4fe0-b1ca-00c490ed9c6b",
            "name": "Cavalry Master",
            "mana_cost": "{2}{W}{W}",
            "type_line": "Creature — Human Knight",
            "oracle_text": (
                "Flanking (Whenever a creature without flanking blocks this creature, the blocking "
                "creature gets -1/-1 until end of turn.)\nOther creatures you control with flanking have "
                "flanking. (Each instance of flanking triggers separately.)"
            ),
            "power": "3",
            "toughness": "3",
            "loyalty": None,
            "defense": None,
            "layout": "normal",
            "released_at": "2006-10-06",
            "colors": ["W"],
            "color_identity": ["W"],
            "keywords": ["Flanking"],
            "produced_mana": [],
            "legalities": {
                "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal",
                "competitivebrawl": "not_legal", "duel": "legal", "future": "not_legal",
                "gladiator": "not_legal", "historic": "not_legal", "legacy": "legal",
                "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "not_legal", "paupercommander": "not_legal", "penny": "legal",
                "pioneer": "not_legal", "predh": "legal", "premodern": "not_legal",
                "standard": "not_legal", "standardbrawl": "not_legal", "timeless": "not_legal",
                "tlr": "not_legal", "vintage": "legal",
            },
            "faces": [],
            "cmc": 4.0,
        },
    ],
    "rulings": [
        {
            "oracle_id": "b3c5b7b6-8002-41f2-87fc-1ed7f9e103ee",
            "published_at": "2005-02-01",
            "source": "wotc",
            "comment": (
                "The divinity counters created by That Which Was Taken are the same type of counter as "
                "those used by the Myojin creatures in the Champions of Kamigawa set."
            ),
        },
        {
            "oracle_id": "b3c5b7b6-8002-41f2-87fc-1ed7f9e103ee",
            "published_at": "2013-07-01",
            "source": "wotc",
            "comment": (
                "Permanents with divinity counters on them have indestructible only while That Which Was "
                "Taken is on the battlefield."
            ),
        },
        {
            "oracle_id": "b3c5b7b6-8002-41f2-87fc-1ed7f9e103ee",
            "published_at": "2014-02-01",
            "source": "wotc",
            "comment": (
                "One That Which Was Taken can put divinity counters on another That Which Was Taken."
            ),
        },
        {
            "oracle_id": "7083dedd-b246-4fe0-b1ca-00c490ed9c6b",
            "published_at": "2006-09-25",
            "source": "wotc",
            "comment": (
                "Cavalry Master adds only one instance of flanking per creature, even if that creature "
                "already has multiple instances of flanking."
            ),
        },
        {
            "oracle_id": "7083dedd-b246-4fe0-b1ca-00c490ed9c6b",
            "published_at": "2006-09-25",
            "source": "wotc",
            "comment": (
                "If a creature without flanking is given flanking by another effect, then this ability "
                "will grant a second instance. Similarly, if a creature loses flanking, then it won’t "
                "get the Calvary Master instance either."
            ),
        },
    ],
}


class QualifiedKeywordGrantTests(InheritedNativeFixture, unittest.TestCase):
    reject = StaticRecipientQualifierNativeTests.reject
    finish = StaticRecipientQualifierNativeTests.finish
    activate = StaticRecipientQualifierNativeTests.activate
    stats = StaticRecipientQualifierNativeTests.stats

    @classmethod
    def setUpClass(cls):
        from native_database_fixture import finish_native_database

        cls.temporary = tempfile.TemporaryDirectory()
        root = Path(cls.temporary.name)
        pool = json.loads((ROOT / "tests/fixtures/shared-card-records.json").read_bytes())["cards"]
        names = ("Isamaru, Hound of Konda", "Plains", "Island", "Swamp", "Grizzly Bears", "Craw Wurm",
                 "Counterspell", "Disenchant", "Murder", "Unsummon", "Turn to Frog", "Vampire Hexmage", "Sol Ring")
        cards = [*_QUALIFIED_GRANT_FIXTURE["cards"], *(pool[name] for name in names)]
        fixture = root / "qualified-grants.json"
        fixture.write_text(json.dumps({**_QUALIFIED_GRANT_FIXTURE, "cards": cards}), encoding="utf-8")
        path = root / "qualified-grants.sqlite3"
        build_fixture_database([fixture], path)
        finish_native_database(cls, path, deck_name="Qualified keyword grants")

    def board(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        private = self.add(game.engine, "Counterspell", seat="C", zone="hand", ref="private-removal")
        return game, private

    def lands(self, game, seat, name, count):
        return [self.add(game.engine, name, seat=seat, ref=f"{name}-{seat}-{i}") for i in range(count)]

    def has_indestructible(self, game, card):
        return "indestructible" in game.engine._combat_keywords(game.state.cards[card.object_id])

    def flanking(self, game, card):
        from quorune.ability_fragments import CombatKeywordTriggerKind, CombatKeywordTriggerSpec

        fragments = game.engine._effective_ability_fragments(game.state.cards[card.object_id])
        return sum(isinstance(f, CombatKeywordTriggerSpec) and f.kind is CombatKeywordTriggerKind.FLANKING
                   for f in fragments)

    def test_both_original_grants_keep_their_printed_siblings_and_runtime_dependencies(self):
        from dataclasses import asdict
        from quorune.ability_fragments import CombatKeywordTriggerKind, CombatKeywordTriggerSpec
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.semantic_runtime.continuous_components import FixedQueryKeywordGrantHandler
        from scripts.build_test_database import _card_payload
        from test_controller_creature_keyword_absence import register_card

        profile = "commander_review"
        for expected in _QUALIFIED_GRANT_FIXTURE["cards"]:
            name = expected["name"]
            with self.subTest(name=name):
                card = self.db.lookup(name, fuzzy=False)
                self.assertEqual(expected, {**_card_payload(card), "faces": list(card.faces)})
                self.assertCountEqual([r for r in _QUALIFIED_GRANT_FIXTURE["rulings"] if r["oracle_id"] == card.oracle_id],
                                      [asdict(row) for row in self.db.rulings(card)])
                ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=profile)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertEqual((), ir.material_residuals)
                for node in ir.faces[0].nodes:
                    self.assertEqual(node.text, card.oracle_text[node.span.start:node.span.end])
                report, semantics = register_card(self.db, self.registry, name)
                self.assertTrue(report["strict_capability_ready"], report["blockers"])
                self.assertEqual("capability_closed", report["trust_basis"])
                programs = semantics.programs_for_oracle(card.oracle_id)
                grant, = [p for p in programs if p.event == "characteristics.evaluate"]
                decoded = FixedQueryKeywordGrantHandler().validate(grant.handlers[0])
                if name == "Cavalry Master":
                    self.assertTrue(any(p.event == "continuous" for p in programs))
                    self.assertEqual(("source_controller", True), (decoded.target_controller, decoded.exclude_source))
                    self.assertEqual(ObjectQuerySpec(zones=("battlefield",), types_all=("creature",),
                                                     keywords_all=("flanking",)), decoded.predicate)
                    self.assertEqual((CombatKeywordTriggerSpec(CombatKeywordTriggerKind.FLANKING, 1),),
                                     decoded.fragments)
                    owner = "combat.trigger.flanking"
                else:
                    self.assertTrue(any(p.event == "activate" for p in programs))
                    self.assertEqual(("any", False), (decoded.target_controller, decoded.exclude_source))
                    self.assertEqual((), decoded.predicate.types_all)
                    self.assertEqual(("Indestructible",), decoded.abilities)
                    state = decoded.predicate.state_predicate
                    self.assertEqual(("divinity", 1), (state.counter_name, state.minimum_counter_count))
                    owner = "permanent.indestructible.ordinary"
                base = "continuous.ability.fixed_query_keyword_grant"
                self.assertTrue({base, owner} <= set(grant.capability_dependencies))
                deps = tuple(key for key in grant.capability_dependencies if key != base)
                missing = replace(grant, capability_dependencies=deps,
                                  capability_closure=self.registry.closure(deps, profile=profile).to_dict())
                result = bind_semantic_program_runtime(missing, capability_registry=self.registry, profile=profile)
                self.assertFalse(result["strict"], result)
                self.assertIn("capability:undeclared_runtime_dependency:" + base, result["blockers"])

    def test_raw_grant_requires_its_keyword_consumer_with_a_fresh_trusted_closure(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from test_controller_creature_keyword_absence import register_card

        profile = "commander_review"
        for name, consumer, sibling_event in (
            ("That Which Was Taken", "permanent.indestructible.ordinary", "activate"),
            ("Cavalry Master", "combat.trigger.flanking", "continuous"),
        ):
            with self.subTest(name=name, consumer=consumer):
                report, semantics = register_card(self.db, self.registry, name)
                self.assertTrue(report["strict_capability_ready"], report["blockers"])
                programs = semantics.programs_for_oracle(report["oracle_id"])
                grant, = [p for p in programs if p.event == "characteristics.evaluate"]
                self.assertTrue(any(p.event == sibling_event for p in programs))
                for original in programs:
                    result = bind_semantic_program_runtime(original, capability_registry=self.registry, profile=profile)
                    self.assertTrue(result["strict"], result["blockers"])
                self.assertIn(consumer, grant.capability_dependencies)
                remaining = tuple(key for key in grant.capability_dependencies if key != consumer)
                self.assertIn("continuous.ability.fixed_query_keyword_grant", remaining)
                closure = self.registry.closure(remaining, profile=profile)
                self.assertTrue(closure.trusted, closure.blockers)
                missing = replace(grant, capability_dependencies=remaining, capability_closure=closure.to_dict())
                denied = bind_semantic_program_runtime(missing, capability_registry=self.registry, profile=profile)
                self.assertEqual(["capability:undeclared_runtime_dependency:" + consumer], denied["blockers"])
                self.assertFalse(denied["strict"])

    def test_verified_grant_query_and_keyword_withdrawals_block_the_printed_abilities(self):
        from functools import cache

        withdraw = cache(self.verified_dependency_withdrawal())
        for name, owner in (("Cavalry Master", "combat.trigger.flanking"),
                            ("That Which Was Taken", "permanent.indestructible.ordinary")):
            card = self.db.lookup(name, fuzzy=False)
            for capability in ("continuous.ability.fixed_query_keyword_grant",
                               "state_query.permanent.public_state_predicate", owner):
                with self.subTest(name=name, capability=capability):
                    self.assert_shared_capability_required(card.oracle_id, capability, withdraw=withdraw)

    def test_only_the_closed_counter_and_existing_keyword_grants_use_this_route(self):
        for text in (
            "Each permanent with exactly one divinity counter on it has indestructible.",
            "Each permanent with a divinity counter on it has hexproof.",
            "Each permanent with a divinity counter on another permanent has indestructible.",
            "Other creatures you control without flanking have flanking.",
            "Other creatures with flanking have flanking.",
            "Other creatures you control with flanking have flanking and haste.",
            "Other creatures you control with flanking have flanking during combat.",
        ):
            self.assertIsNone(recipient_qualified_static_handler(text), text)
        for record in _QUALIFIED_GRANT_FIXTURE["cards"]:
            text = record["oracle_text"].splitlines()[-1]
            with patch("quorune.compiler.continuous_templates.fixed_query_keyword_grant_handler", return_value=None):
                self.assertIsNone(recipient_qualified_static_handler(text))

    def test_existing_divinity_counters_protect_all_controllers_only_while_source_remains(self):
        game, private = self.board(1116240)
        source = self.add(game.engine, "That Which Was Taken", zone="hand")
        bearer = self.add(game.engine, "Grizzly Bears", seat="B")
        bearer.counters["divinity"] = 1
        artifact = self.add(game.engine, "Sol Ring", seat="D")
        artifact.counters["divinity"] = 2
        other = self.add(game.engine, "Grizzly Bears", ref="different-counter")
        other.counters["charge"] = 1
        kill = self.add(game.engine, "Murder", seat="C", zone="hand")
        remove = self.add(game.engine, "Disenchant", seat="B", zone="hand")
        self.lands(game, "A", "Plains", 5)
        self.lands(game, "C", "Swamp", 3)
        self.lands(game, "B", "Plains", 2)
        scenario.prepare_checkpoint(self, game, source, kill, remove)
        self.assertFalse(self.has_indestructible(game, bearer))
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([True, True, False, False],
                         [self.has_indestructible(game, c) for c in (bearer, artifact, other, source)])
        self.cast(game, "C", kill, [bearer.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[bearer.object_id].zone)
        self.cast(game, "B", remove, [source.ref])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        for card, count in ((bearer, 1), (artifact, 2)):
            self.assertEqual(count, game.state.cards[card.object_id].counters["divinity"])
            self.assertFalse(self.has_indestructible(game, card))
        self.finish(game, private)

    def test_paid_activation_excludes_itself_but_can_protect_a_second_copy_until_counter_removal(self):
        game, private = self.board(1116241)
        source = self.add(game.engine, "That Which Was Taken", ref="source")
        target = self.add(game.engine, "That Which Was Taken", seat="B", ref="other-copy")
        hexmage = self.add(game.engine, "Vampire Hexmage", seat="C")
        lands = self.lands(game, "A", "Plains", 4)
        scenario.prepare_checkpoint(self, game, source, target, hexmage)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = [row for row in actions if row["id"].startswith("activate:" + source.ref + ":")]
        refs = offer["target_schema"]["legal_refs"]
        self.assertNotIn(source.ref, refs)
        self.assertTrue({target.ref, hexmage.ref, lands[0].ref} <= set(refs))
        self.reject(game, "A", {"action_id": offer["id"], "targets": [source.ref], "pay": "auto"})
        self.activate(game, "A", source, targets=[target.ref])
        self.assertTrue(all(game.state.cards[c.object_id].tapped for c in (source, *lands)))
        self.assertFalse(self.has_indestructible(game, target))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.cards[target.object_id].counters["divinity"])
        self.assertTrue(self.has_indestructible(game, target))
        self.assertFalse(self.has_indestructible(game, source))
        self.activate(game, "C", hexmage, targets=[target.ref])
        self.assertIsNone(self.resolve(game))
        self.assertFalse(self.has_indestructible(game, target))
        self.assertNotIn("divinity", game.state.cards[target.object_id].counters)
        self.finish(game, private)

    def test_layer_six_adds_one_instance_per_giver_after_flanking_changes(self):
        from quorune.ability_fragments import CombatKeywordTriggerKind, CombatKeywordTriggerSpec, canonical_ability_fragments
        from quorune.compiler.continuous_templates import fixed_query_keyword_grant_handler
        from quorune.continuous_effects import (
            CharacteristicState, ContinuousEffect, ContinuousOperation, Layer, evaluate_continuous_effects,
        )
        from quorune.semantic_runtime import ContinuousEffectSourceContext, default_continuous_effect_component_registry

        def lower(descriptor, timestamp):
            context = ContinuousEffectSourceContext(
                source_object_id=f"giver-{timestamp}", source_ref=f"G{timestamp}", source_controller="A",
                source_timestamp=timestamp, component_id="grant",
            )
            effect, = default_continuous_effect_component_registry().lower(descriptor, context)
            return effect

        rule = self.db.lookup("Cavalry Master").oracle_text.splitlines()[-1]
        descriptor = recipient_qualified_static_handler(rule)[1]
        first, second = (lower(descriptor, stamp) for stamp in (1, 2))
        grant = lower(fixed_query_keyword_grant_handler("Creatures you control have flanking.")[1], 3)
        lose = ContinuousEffect(
            effect_id="lose", source_id="removal", layer=Layer.ABILITY, sublayer="6", timestamp=4,
            operations=(ContinuousOperation("remove_ability", "Flanking"),),
        )
        receiver = {"object_id": "body", "logical_object_id": "body@0", "ref": "body",
                    "zone": "battlefield", "controller": "A", "owner": "A"}
        fragment = CombatKeywordTriggerSpec(CombatKeywordTriggerKind.FLANKING, 1)
        for printed, effects, expected in (
            (0, (first, second), 0),
            (0, (first, grant), 2),
            (2, (first,), 3),
            (2, (first, second), 4),
            (2, (first, second, lose), 0),
        ):
            with self.subTest(printed=printed, expected=expected):
                base = CharacteristicState(name="Knight", controller="A", card_types={"Creature"},
                                           abilities=["Flanking"] if printed else [],
                                           ability_fragments=[fragment] * printed, power=3, toughness=3)
                current = evaluate_continuous_effects(base, effects, context=receiver).characteristics
                self.assertEqual((fragment,) * expected, canonical_ability_fragments(current["ability_fragments"]))

    def test_flanking_grants_leave_with_a_giver_but_three_block_triggers_remain(self):
        from quorune.block_transitions import BlockKeywordTriggerOccurrence

        game, private = self.board(1116242)
        first, second = [self.add(game.engine, "Cavalry Master", ref=f"master-{i}") for i in range(2)]
        for card in (first, second):
            card.acquired_control_turn_count = -1
        third = self.add(game.engine, "Cavalry Master", zone="hand", ref="later-master")
        foreign = self.add(game.engine, "Cavalry Master", seat="B", ref="foreign-master")
        ordinary = self.add(game.engine, "Grizzly Bears")
        blocker = self.add(game.engine, "Craw Wurm", seat="B")
        bounce = self.add(game.engine, "Unsummon", seat="D", zone="hand")
        self.lands(game, "A", "Plains", 4)
        self.lands(game, "D", "Island", 1)
        scenario.prepare_checkpoint(self, game, third, bounce)
        self.assertEqual([2, 2, 1, 0], [self.flanking(game, c) for c in (first, second, foreign, ordinary)])
        self.cast(game, "A", third)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([3, 3, 3, 1, 0], [self.flanking(game, c) for c in (first, second, third, foreign, ordinary)])
        self.attack(game, [(first, "B"), (second, "B")])
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
        block = {"action_id": "block", "blocks": {blocker.ref: first.ref, foreign.ref: second.ref}}
        self.reject(game, "C", block)
        scenario.accepted_action(self, game.act, "pilot:B", block)
        self.assertEqual("trigger.order", game.state.pending_decision.kind)
        game = self.replay(game, load=True)
        batch, = game.state.pending_trigger_batches
        refs = [item.ref for item in batch.items]
        self.assertEqual(3, len(refs))
        order = {"action_id": "order", "triggers": refs}
        self.reject(game, "B", order)
        scenario.accepted_action(self, game.act, "pilot:A", order)
        occurrences = [BlockKeywordTriggerOccurrence.from_dict(item.context["block_keyword_trigger"])
                       for item in game.state.stack]
        self.assertCountEqual([0, 1, 2], [row.instance_index for row in occurrences])
        self.assertEqual(3, len({row.occurrence_id for row in occurrences}))
        self.assertTrue(all(row.source.object_id == first.object_id and row.affected.object_id == blocker.object_id
                            for row in occurrences))
        self.cast(game, "D", bounce, [third.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[third.object_id].zone)
        self.assertEqual(2, self.flanking(game, first))
        game = self.replay(game, load=True)
        for expected in ((5, 3), (4, 2), (3, 1)):
            self.resolve_top(game)
            self.assertEqual(expected, self.stats(game, blocker))
        self.assertEqual((3, 3), self.stats(game, foreign))
        self.finish(game, private)

    def test_losing_abilities_ends_both_flanking_eligibility_and_the_grant_to_other_creatures(self):
        game, private = self.board(1116243)
        first = self.add(game.engine, "Cavalry Master", ref="first-master")
        second = self.add(game.engine, "Cavalry Master", ref="second-master")
        change = self.add(game.engine, "Turn to Frog", zone="hand", seat="B")
        self.lands(game, "B", "Island", 2)
        scenario.prepare_checkpoint(self, game, first, change)
        self.assertEqual([2, 2], [self.flanking(game, card) for card in (first, second)])
        self.cast(game, "B", change, [second.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual([1, 0], [self.flanking(game, card) for card in (first, second)])
        self.finish(game, private)
