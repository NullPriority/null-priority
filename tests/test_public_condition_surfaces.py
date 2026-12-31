from __future__ import annotations

import scenario_protocol_fixture as scenario
from pathlib import Path
from collections.abc import Mapping
from dataclasses import replace
import json
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT, packet_without_decision_capability
from inherited_composition_fixture import InheritedNativeFixture
from runtime_assertion_support import assert_rejected_action_preserves_state_hash as reject_unchanged
import test_dungeon_progress as dungeon
from quorune.rules.capabilities import load_default_capability_registry
from quorune.engine import TURN_STEPS
from quorune.haste import summoning_sickness_prohibits_attack
from quorune.compiler.public_state_queries import fixed_public_state_condition
from quorune.compiler.public_condition_surfaces import fixed_condition_subject_extension
from quorune.oracle_ir import compile_oracle_card
from quorune.preflight import card_semantic_status
from quorune.continuous_conditions import FixedPublicStateConditionSpec
from quorune.object_predicate import ObjectQuerySpec
from test_granted_skulk import record
from scripts.build_test_database import build_fixture_database
import test_spree_mode_costs as spree
from native_database_fixture import native_database_teardown, finish_bound_native_database


class PublicConditionSurfaceCompilerTests(unittest.TestCase):
    def test_permanent_card_type_intersections_and_passive_history_boolean_terms(self):
        for phrase, types in (('a land creature', ('creature','land')),
                              ('an artifact creature', ('artifact','creature')),
                              ('an enchantment creature', ('creature','enchantment'))):
            with self.subTest(phrase=phrase):
                condition = fixed_public_state_condition('you control '+phrase, source_name='Surface Observer')
                self.assertIsNotNone(condition)
                self.assertEqual(types, condition.quantity.query.types_all)
                self.assertEqual((), condition.quantity.query.types_any)
                self.assertEqual(condition.to_dict(), FixedPublicStateConditionSpec.from_dict(condition.to_dict()).to_dict())
        condition = fixed_public_state_condition(
            'you control a land creature or a land entered the battlefield under your control this turn',
            source_name='Surface Observer')
        self.assertIsNotNone(condition)
        self.assertEqual('any', condition.kind.value)
        self.assertEqual(('creature','land'), condition.terms[0].quantity.query.types_all)
        self.assertEqual('permanent_entered', condition.terms[1].history_query.event)
        self.assertEqual(('land',), condition.terms[1].history_query.types_all)
        ordinary_union = fixed_public_state_condition(
            'you control an artifact or an enchantment', source_name='Surface Observer')
        self.assertIsNotNone(ordinary_union)
        self.assertEqual('any', ordinary_union.kind.value)
        self.assertEqual((('artifact',),('enchantment',)), tuple(
            term.quantity.query.types_all for term in ordinary_union.terms))
        for text in ('creature creature','instant creature','land permanent','land mystery'):
            self.assertIsNone(fixed_condition_subject_extension(text))
        self.assertIsNone(fixed_public_state_condition(
            'you control a land creature or an unrepresented event happened this turn',source_name='Surface Observer'))

    def test_aliases_reuse_exact_existing_typed_conditions_and_legacy_codecs(self):
        pairs = (("there's a Lesson card in your graveyard", 'there is a Lesson card in your graveyard'),
            ('there’s a Lesson card in your graveyard', 'there is a Lesson card in your graveyard'),
            ('this Aura entered this turn', 'this enchantment entered this turn'),
            ('you had another creature enter the battlefield under your control this turn',
                'another creature entered the battlefield under your control this turn'))
        for source, canonical in pairs:
            with self.subTest(source=source):
                actual = fixed_public_state_condition(source, source_name='Surface Observer')
                expected = fixed_public_state_condition(canonical, source_name='Surface Observer')
                self.assertIsNotNone(actual)
                self.assertEqual(expected.to_dict(), actual.to_dict())
                self.assertEqual(actual.to_dict(), FixedPublicStateConditionSpec.from_dict(actual.to_dict()).to_dict())

    def test_colorless_nontoken_and_nonbasic_queries_preserve_every_qualifier(self):
        cases = (('you control another colorless creature', 'colorless', True),
            ('an opponent controls a nontoken white permanent', 'token', False),
            ('an opponent controls a nonbasic land', 'excluded_supertypes', ('basic',)))
        for text, field, expected in cases:
            with self.subTest(text=text):
                condition = fixed_public_state_condition(text, source_name='Surface Observer')
                self.assertIsNotNone(condition)
                self.assertEqual(expected, getattr(condition.quantity.query, field))
                if field == 'token':
                    self.assertEqual(('W',), condition.quantity.query.colors_all)
                    self.assertEqual((), condition.quantity.query.types_all)
                if field == 'colorless':
                    self.assertTrue(condition.quantity.exclude_source)
                    self.assertEqual(('creature',), condition.quantity.query.types_all)
                if field == 'excluded_supertypes':self.assertEqual(('land',),condition.quantity.query.types_all)
        for text in ('nontoken white and blue permanent','nonbasic creature','colorless cards in your hand'):
            self.assertIsNone(fixed_condition_subject_extension(text))

    def test_source_spans_unsupported_neighbors_and_surface_omissions(self):
        text="This creature gets +1/+2 as long as an opponent controls a nonbasic land."
        ir=compile_oracle_card(record(text,'Creature'),capability_registry=load_default_capability_registry())
        self.assertEqual('exact',ir.status,ir.material_residuals)
        node,=ir.faces[0].nodes
        self.assertEqual(text,node.text)
        self.assertEqual((0,len(text)),(node.span.start,node.span.end))
        method='test_nonbasic_source_keeps_its_exact_basic_supertype_exclusion'
        # The generic quantity owner retains the complete qualifier when the
        # narrower surface extension is absent.
        with patch('quorune.compiler.public_condition_surfaces.fixed_condition_subject_extension',return_value=None):
            getattr(type(self)(method),method)()
        original=ObjectQuerySpec.to_dict
        def omitted(query,*args,**kwargs):
            payload=original(query,*args,**kwargs)
            if 'basic' in query.excluded_supertypes:
                payload={**payload,'excluded_supertypes':[]}
            return payload
        with patch.object(ObjectQuerySpec,'to_dict',new=omitted):
            with self.assertRaises(AssertionError):getattr(type(self)(method),method)()
        for bad in (text.replace('nonbasic land','nonbasic creature'),
                    text.replace('nonbasic land','stickered permanent'),
                    text.replace('+1/+2','+X/+X')):
            self.assertNotEqual('exact',compile_oracle_card(record(bad,'Creature'),
                capability_registry=load_default_capability_registry()).status)

    def test_nonbasic_source_keeps_its_exact_basic_supertype_exclusion(self):
        text='This creature gets +1/+2 as long as an opponent controls a nonbasic land.'
        ir=compile_oracle_card(record(text,'Creature'),capability_registry=load_default_capability_registry())
        self.assertEqual('exact',ir.status,ir.material_residuals)
        queries=[]
        def visit(value):
            if isinstance(value,Mapping):
                if tuple(value.get('types_all',()))==('land',) and 'excluded_supertypes' in value:
                    queries.append(value)
                for child in value.values():visit(child)
            elif isinstance(value,(list,tuple)):
                for child in value:visit(child)
        for face in ir.faces:
            for node in face.nodes:visit(node.handlers)
        self.assertTrue(queries)
        self.assertTrue(all(tuple(query['excluded_supertypes'])==('basic',) for query in queries))


class PublicConditionSurfaceRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = spree.SpreeModeCostRuntimeTests.session
    add = spree.SpreeModeCostRuntimeTests.add
    prepare = spree.SpreeModeCostRuntimeTests.prepare
    checkpoint = spree.SpreeModeCostRuntimeTests.checkpoint
    resolve = spree.SpreeModeCostRuntimeTests.resolve
    replay = spree.SpreeModeCostRuntimeTests.replay
    assert_closed = spree.SpreeModeCostRuntimeTests.assert_closed
    reject = spree.SpreeModeCostRuntimeTests.reject

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        path = Path(cls.temp.name) / 'public-condition-surfaces.sqlite3'
        build_fixture_database([ROOT / 'tests/fixtures/bound-effect-program-cards.json',
            ROOT / 'tests/fixtures/public-condition-surface-cards.json'], path)
        finish_bound_native_database(cls, path, deck_name='Public condition surfaces')

    tearDownClass = native_database_teardown(temporary_attribute='temp')

    def cast(self, session, card, targets=(), actor='A'):
        result=session.act('pilot:'+actor,{'action_id':'cast:'+card.ref,'targets':list(targets),'pay':'auto'})
        self.assertTrue(result.ok,result.summary)
        self.assertIsNone(self.resolve(session))

    def stats(self, session, card):
        current=session.state.cards[card.object_id]
        return tuple(session.engine._effective_card_data(current)[key] for key in ('power','toughness'))

    def produce_mana(self, session, land, actor='A'):
        actions=session.packet('pilot:'+actor,full=True)['decision']['ctx']['legal']['actions']
        action=next(row for row in actions
            if row.get('action')=='activate' and row.get('source')==land.ref)
        result = scenario.accepted_action(self, session.act, 'pilot:'+actor,{'action_id':action['id']})

    def test_actual_wrestlers_distinguish_one_land_creature_from_split_types_and_land_history(self):
        session = self.session(61135108)
        source = self.add(session.engine, 'Earth Rumble Wrestlers')
        self.assert_closed(session, source)
        from quorune.card_programs import bind_semantic_program_runtime
        conditional = next(program for program in session.engine.semantics.programs_for_oracle(source.oracle_id)
                           if program.handlers)
        history_capability = 'condition.history.fixed_public_query'
        self.assertIn(history_capability, conditional.capability_dependencies)
        dependencies = tuple(cap for cap in conditional.capability_dependencies if cap != history_capability)
        stripped = replace(conditional, coverage=[], capability_dependencies=dependencies,
                           capability_closure=self.registry.closure(dependencies, profile='commander_review').to_dict())
        binding = bind_semantic_program_runtime(stripped, capability_registry=self.registry, profile='commander_review')
        self.assertFalse(binding['strict'])
        self.assertIn('capability:undeclared_runtime_dependency:'+history_capability, binding['blockers'])
        self.add(session.engine, 'Generic Bound Body', ref='creature-only-negative')
        self.add(session.engine, 'Forest', ref='land-only-negative')
        foreign = self.add(session.engine, 'Dryad Arbor', seat='B', ref='foreign-land-creature-negative')
        self.assertEqual(('3','4'), self.stats(session, source))
        self.assertNotIn('trample', session.engine._combat_keywords(source))
        living_land = self.add(session.engine, 'Dryad Arbor', ref='own-land-creature-positive')
        self.assert_closed(session, living_land)
        self.assertEqual(('4','4'), self.stats(session, source))
        self.assertIn('trample', session.engine._combat_keywords(source))
        bounce = self.add(session.engine, 'Boomerang', zone='hand')
        land = self.add(session.engine, 'Forest', zone='hand', ref='actual-history-land')
        private = self.add(session.engine, 'Generic Bound Growth', seat='C', zone='hand', ref='condition-private-negative')
        scenario.prepare_checkpoint(self, session, mana={'U':2})
        self.reject(session, 'cast:'+bounce.ref, 'B', targets=[living_land.ref], pay='auto')
        self.cast(session, bounce, (living_land.ref,))
        self.assertEqual('hand', session.state.cards[living_land.object_id].zone)
        self.assertEqual(('3','4'), self.stats(session, source))
        self.assertNotIn('trample', session.engine._combat_keywords(session.state.cards[source.object_id]))
        session = self.replay(session, load=True)
        actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        offered = next(row for row in actions if row['id']=='play-land:'+land.ref)
        self.reject(session, offered['id'], 'D')
        result = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id':offered['id']})
        self.assertEqual('battlefield', session.state.cards[land.object_id].zone)
        self.assertEqual(('4','4'), self.stats(session, source))
        self.assertIn('trample', session.engine._combat_keywords(session.state.cards[source.object_id]))
        self.assertEqual('battlefield', session.state.cards[foreign.object_id].zone)
        turn = session.state.turn_sequence
        for _ in range(64):
            if session.state.turn_sequence != turn:
                break
            decision = session.state.pending_decision
            principal = session.pending_principals()[0]
            if decision.kind == 'priority': command={'action_id':'pass'}
            elif decision.kind == 'combat.attackers': command={'action_id':'attack','attackers':{}}
            elif decision.kind == 'combat.blockers': command={'action_id':'block','blocks':{}}
            elif decision.kind == 'cleanup.discard':
                ctx=session.packet(principal,full=True)['decision']['ctx']
                command={'a':'discard','cards':[row['id'] for row in ctx['hand'][:ctx['count']]]}
            else: self.fail('Unexpected public-condition decision '+decision.kind)
            result = scenario.accepted_action(self, session.act, principal,command)
        self.assertGreater(session.state.turn_sequence, turn)
        self.assertEqual(('3','4'), self.stats(session, source))
        self.assertNotIn('trample', session.engine._combat_keywords(session.state.cards[source.object_id]))
        self.assertIn('reach', session.engine._combat_keywords(session.state.cards[source.object_id]))
        for actor in 'ABD': self.assertNotIn(private.ref, json.dumps(session.packet('pilot:'+actor,full=True)))
        self.assertIn(private.ref, json.dumps(session.packet('pilot:C',full=True)))
        self.replay(session, load=True)

    def test_actual_skyshroud_elite_distinguishes_basic_supertype_from_basic_land_types(self):
        session = self.session(61135101)
        source = self.add(session.engine, 'Skyshroud Elite', ref='actual-nonbasic-observer')
        self.assert_closed(session, source)
        self.add(session.engine, 'Tundra', ref='own-nonbasic-control')
        self.add(session.engine, 'Wastes', seat='B', ref='basic-no-land-subtypes')
        self.assertEqual(('1','1'),tuple(session.engine._effective_card_data(source)[k]
            for k in ('power','toughness')))
        dual=self.add(session.engine, 'Tundra', seat='B', ref='nonbasic-with-basic-types')
        self.assertEqual(('2','3'),tuple(session.engine._effective_card_data(source)[k]
            for k in ('power','toughness')))
        spell=self.add(session.engine,'Boomerang',zone='hand',ref='return-opponent-nonbasic')
        scenario.prepare_checkpoint(self, session, spell, mana={'U':2})
        self.reject(session,'cast:'+spell.ref,'C',targets=[dual.ref],pay='auto')
        self.cast(session,spell,(dual.ref,))
        self.assertEqual('hand',session.state.cards[dual.object_id].zone)
        self.assertEqual(('1','1'),self.stats(session,source))
        self.replay(session,load=True)

    def test_actual_beasts_excludes_white_tokens_and_own_permanents_after_native_bounce(self):
        session=self.session(61135102)
        source=self.add(session.engine,'Beasts of Bogardan',ref='nontoken-white-observer')
        self.assert_closed(session,source)
        self.add(session.engine,'Elite Vanguard',ref='own-white-negative')
        session.engine.create_token('B',name='White token negative',characteristics={
            'type_line':'Token Creature — Soldier','colors':['W'],'power':'1','toughness':'1','keywords':[]})
        self.assertEqual(('3','3'),self.stats(session,source))
        other=self.add(session.engine,'Elite Vanguard',seat='C',ref='foreign-white-positive')
        self.assertEqual(('4','4'),self.stats(session,source))
        bounce=self.add(session.engine,'Unsummon',zone='hand',ref='return-nontoken-white')
        self.prepare(session,mana={'U':1});self.checkpoint(session)
        self.cast(session,bounce,(other.ref,))
        self.assertEqual(('3','3'),self.stats(session,source))
        self.assertIn('protection',str(session.engine._effective_card_data(session.state.cards[source.object_id])['ability_fragments']).lower())
        self.replay(session,load=True)

    def test_actual_lesson_conditions_use_own_public_graveyard_and_native_exile_with_private_draw(self):
        session=self.session(61135103)
        aang=self.add(session.engine,'Aang, A Lot to Learn',ref='lesson-vigilance-observer')
        flyer=self.add(session.engine,'First-Time Flyer',ref='lesson-stats-observer')
        for source in (aang,flyer):self.assert_closed(session,source)
        self.add(session.engine,'Elemental Summoning',seat='B',zone='graveyard',ref='foreign-lesson-negative')
        own=self.add(session.engine,'Elemental Summoning',zone='hand',ref='own-lesson-location')
        self.add(session.engine,'Wandering Ones',zone='graveyard',ref='nonlesson-negative')
        self.assertNotIn('vigilance',session.engine._combat_keywords(aang))
        self.assertEqual(('1','2'),self.stats(session,flyer))
        session.engine.move_card(own.object_id,'graveyard',log=False)
        self.assertIn('vigilance',session.engine._combat_keywords(aang))
        self.assertEqual(('2','3'),self.stats(session,flyer))
        spell=self.add(session.engine,'Cremate',seat='B',zone='hand',ref='exile-own-lesson')
        scenario.prepare_checkpoint(self, session, spell, actor='B', active='A', mana={'B':1})
        before=set(session.state.players['B'].zones['hand'])
        self.reject(session,'cast:'+spell.ref,'D',targets=[own.ref],pay='auto')
        self.cast(session,spell,(own.ref,),actor='B')
        drawn,=set(session.state.players['B'].zones['hand'])-before
        ref=session.state.cards[drawn].ref
        self.assertIn(ref,json.dumps(session.packet('pilot:B',full=True)))
        for actor in 'ACD':self.assertNotIn(ref,json.dumps(session.packet('pilot:'+actor,full=True)))
        self.assertNotIn('vigilance',session.engine._combat_keywords(session.state.cards[aang.object_id]))
        self.assertEqual(('1','2'),self.stats(session,flyer))
        self.replay(session,load=True)

    def test_actual_other_entry_conditions_ignore_self_and_retain_departed_entry_through_reload(self):
        session=self.session(61135104)
        stag=self.add(session.engine,'Saddled Rimestag',zone='hand',ref='another-entry-stag')
        elk=self.add(session.engine,'Bellowing Elk',zone='hand',ref='another-entry-elk')
        bounce=self.add(session.engine,'Unsummon',zone='hand',ref='return-earlier-creature')
        island=self.add(session.engine,'Island',ref='entry-history-response-mana')
        for source in (stag,elk,bounce):self.assert_closed(session,source)
        self.prepare(session,mana={'C':4,'G':2,'U':1});self.checkpoint(session)
        self.cast(session,stag)
        self.assertEqual(('2','2'),self.stats(session,stag))
        session=self.replay(session,load=True)
        self.cast(session,elk)
        self.assertEqual(('4','4'),self.stats(session,stag))
        self.assertTrue({'trample','indestructible'}<=session.engine._combat_keywords(session.state.cards[elk.object_id]))
        self.produce_mana(session,island)
        self.cast(session,bounce,(stag.ref,))
        self.assertEqual('hand',session.state.cards[stag.object_id].zone)
        self.assertTrue({'trample','indestructible'}<=session.engine._combat_keywords(session.state.cards[elk.object_id]))
        self.replay(session,load=True)

    def test_old_source_incarnation_counts_as_another_after_native_return_and_recast(self):
        session=self.session(61135105)
        stag=self.add(session.engine,'Saddled Rimestag',zone='hand',ref='return-recast-stag')
        bounce=self.add(session.engine,'Unsummon',zone='hand',ref='return-own-incarnation')
        self.prepare(session,mana={'C':2,'G':2,'U':1});self.checkpoint(session)
        self.cast(session,stag)
        original=session.state.cards[stag.object_id].logical_object_id
        self.assertEqual(('2','2'),self.stats(session,stag))
        self.cast(session,bounce,(stag.ref,))
        self.cast(session,stag)
        self.assertNotEqual(original,session.state.cards[stag.object_id].logical_object_id)
        self.assertEqual(('4','4'),self.stats(session,stag))
        self.replay(session,load=True)

    def test_actual_aggressor_uses_another_current_colorless_creature_for_native_haste_attack(self):
        session=self.session(61135106)
        source=self.add(session.engine,'Eldrazi Aggressor',zone='hand',ref='actual-colorless-haste')
        self.add(session.engine,'Wastes',ref='colorless-noncreature-negative')
        self.add(session.engine,'Ornithopter',seat='B',ref='foreign-colorless-negative')
        support=self.add(session.engine,'Ornithopter',zone='hand',ref='own-colorless-support')
        bounce=self.add(session.engine,'Unsummon',zone='hand',ref='remove-haste-after-declaration')
        island=self.add(session.engine,'Island',ref='combat-response-mana')
        scenario.prepare_checkpoint(self, session, source, mana={'C':2,'R':1,'U':1})
        self.cast(session,source)
        current=session.state.cards[source.object_id]
        self.assertEqual([],session.engine._effective_card_data(current)['colors'])
        self.assertNotIn('haste',session.engine._combat_keywords(current))
        self.assertTrue(summoning_sickness_prohibits_attack(session.engine,current))

        def assert_condition(expected):
            for viewer in ("pilot:A", "pilot:B"):
                board = session.packet(viewer, full=True)["state"]["players"]["A"]["bf"]
                projected = next(row for row in board if row["id"] == source.ref)
                self.assertNotIn("acquired_control_turn_count", projected)
                self.assertEqual(expected, projected.get("summoning_sick"))
                self.assertNotIn("summoning_sick", next(row for row in board if row["id"] == island.ref))

        assert_condition(1)
        self.cast(session,support)
        self.assertIn('haste',session.engine._combat_keywords(current))
        assert_condition(None)
        for _ in range(24):
            if session.state.pending_decision.kind=='combat.attackers':break
            result = scenario.accepted_action(self, session.act, session.pending_principals()[0],{'action_id':'pass'})
        self.assertEqual('combat.attackers',session.state.pending_decision.kind)
        self.reject(session,'attack','B',attackers={source.ref:'B'})
        result=session.act('pilot:A',{'action_id':'attack','attackers':{source.ref:'B'}})
        self.assertTrue(result.ok,result.summary)
        self.produce_mana(session,island)
        self.cast(session,bounce,(support.ref,))
        current=session.state.cards[source.object_id]
        self.assertNotIn('haste',session.engine._combat_keywords(current))
        self.assertEqual('B',current.attacking)
        assert_condition(1)
        self.replay(session,load=True)

    def test_actual_rescue_reads_aura_entry_turn_and_expires_before_native_shock(self):
        session=self.session(61135107)
        body=self.add(session.engine,'Wandering Ones',ref='old-enchanted-creature')
        source=self.add(session.engine,"Shardmage's Rescue",zone='hand',ref='new-aura-entry-source')
        shock=self.add(session.engine,'Shock',seat='B',zone='hand',ref='test-entry-turn-hexproof')
        mountain=self.add(session.engine,'Mountain',seat='B',ref='next-turn-shock-mana')
        self.assert_closed(session,source)
        self.prepare(session,mana={'W':1})
        e=session.engine;e.state.players['B'].mana_pool['R']=1
        e.state.phase_index=TURN_STEPS.index(('ending','end_step'));e.state.phase='ending';e.state.step='end_step'
        self.checkpoint(session)
        self.cast(session,source,(body.ref,))
        self.assertIn('hexproof',session.engine._combat_keywords(session.state.cards[body.object_id]))
        turn=session.state.turn_sequence
        result=session.act('pilot:A',{'action_id':'pass'});self.assertTrue(result.ok,result.summary)
        self.reject(session,'cast:'+shock.ref,'B',targets=[body.ref],pay='auto')
        for _ in range(12):
            if session.state.turn_sequence!=turn:break
            result = scenario.accepted_action(self, session.act, session.pending_principals()[0],{'action_id':'pass'})
        self.assertGreater(session.state.turn_sequence,turn)
        self.assertNotIn('hexproof',session.engine._combat_keywords(session.state.cards[body.object_id]))
        self.assertEqual(('2','2'),self.stats(session,body))
        self.produce_mana(session,mountain,actor='B')
        self.cast(session,shock,(body.ref,),actor='B')
        self.assertEqual('graveyard',session.state.cards[body.object_id].zone)
        self.assertEqual('graveyard',session.state.cards[source.object_id].zone)
        self.replay(session,load=True)

    def test_dropping_basic_supertype_exclusion_is_killed_by_the_actual_native_control(self):
        original=ObjectQuerySpec.to_dict
        def remove_exclusion(query,*args,**kwargs):
            payload=original(query,*args,**kwargs)
            if 'basic' in query.excluded_supertypes:
                payload={**payload,'excluded_supertypes':[]}
            return payload
        method='test_actual_skyshroud_elite_distinguishes_basic_supertype_from_basic_land_types'
        with patch.object(ObjectQuerySpec,'to_dict',new=remove_exclusion):
            with self.assertRaises(AssertionError):
                getattr(type(self)(method),method)()


class ControlledEntryHistoryTests(InheritedNativeFixture, unittest.TestCase):
    """CR 603.4 and 608.2. Only the end-step condition is an intervening if."""

    _choose = dungeon.DungeonVentureNativeTests._choose
    _room_options = dungeon.DungeonVentureNativeTests._room_options
    _order_triggers = dungeon.DungeonVentureNativeTests._order_triggers

    @classmethod
    def setUpClass(cls):
        from fixture_db_support import write_fixture_card_subset

        cls.temporary = tempfile.TemporaryDirectory()
        root = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        file = root / "controlled-entry.json"
        bard_id = "1a304703-6b48-4f3f-bd41-7f10ce0a751c"
        common = {"layout": "normal", "loyalty": None, "defense": None, "produced_mana": [], "faces": []}
        legalities = {
            "alchemy": "not_legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
            "duel": "legal", "future": "not_legal", "gladiator": "legal", "historic": "legal", "legacy": "legal",
            "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal", "pauper": "not_legal",
            "paupercommander": "not_legal", "pioneer": "legal", "predh": "not_legal", "premodern": "not_legal",
            "standard": "not_legal", "standardbrawl": "not_legal", "timeless": "legal", "vintage": "legal",
        }
        cards = [
            {
                **common, "oracle_id": bard_id, "name": "Wandering Troubadour", "type_line": "Creature — Dragon Bard",
                "mana_cost": "{3}{G}", "cmc": 4.0, "power": "4", "toughness": "2", "released_at": "2021-07-23",
                "colors": ["G"], "color_identity": ["G"], "keywords": ["Venture into the dungeon"],
                "legalities": {**legalities, "penny": "not_legal", "tlr": "not_legal"},
                "oracle_text": (
                    "At the beginning of your end step, if you had a land enter the battlefield under your control "
                    "this turn, venture into the dungeon. (Enter the first room or advance to the next room.)"
                ),
            },
            {
                **common, "oracle_id": "fd92b588-f273-4206-9887-34e6877fc14f", "name": "Park Heights Pegasus",
                "type_line": "Creature — Pegasus", "mana_cost": "{G}{W}", "cmc": 2.0, "power": "2", "toughness": "1",
                "released_at": "2022-04-29", "colors": ["G", "W"], "color_identity": ["G", "W"],
                "keywords": ["Flying", "Trample"], "legalities": {**legalities, "penny": "legal", "tlr": "legal"},
                "oracle_text": (
                    "Flying, trample\nWhenever this creature deals combat damage to a player, draw a card if you had "
                    "two or more creatures enter the battlefield under your control this turn."
                ),
            },
        ]
        comments = (
            "A player may only have one dungeon in the command zone at a time.",
            "Choosing the dungeon or room to venture into is part of resolving the venture into the "
            "dungeon keyword action. Once that choice is made, players may not respond until after the "
            "appropriate room ability has triggered.",
            "Dungeon cards are not part of a player's deck or sideboard. In both constructed and limited "
            "formats, players can use any dungeon card when they venture into the dungeon.",
            "Dungeons are removed from the game as a state-based action.",
            "If you somehow venture into the dungeon while a room's ability is on the stack, you will "
            "continue on in the dungeon. If you're already in the last room, complete that dungeon and "
            "start a new one.",
            "Moving into a dungeon room will cause its room ability to trigger.",
            "Once you resolve the last room ability of a dungeon, that dungeon is now completed and is "
            "removed from the game.",
            "The player venturing into the dungeon chooses which dungeon they will venture into. They "
            "may choose a dungeon that they have already completed this game.",
            "To venture into the dungeon, a player moves their venture marker into the next room of the "
            "dungeon they are currently in. If they aren't currently in a dungeon, that player instead "
            "chooses a dungeon card from outside the game, puts it into the command zone, and moves "
            "their venture marker onto the first room.",
            "You can only move forward (well, downward) in a dungeon, never backwards or sideways.",
        )
        payload = {
            "schema_version": 1,
            "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
            "cards": cards,
            "rulings": [{"oracle_id": bard_id, "source": "wotc", "published_at": "2021-07-23", "comment": comment}
                        for comment in comments],
        }
        file.write_text(json.dumps(payload), encoding="utf-8")
        witnesses = [
            write_fixture_card_subset(fixtures, root, filename, names)
            for filename, names in (
                ("declared-attack-recipient-damage-cards.json", ["Dragon Hatchling"]),
                ("limited-event-triggers.json", ["Pouncing Cheetah"]),
                ("qualified-attack-cards.json", ["Swamp"]),
                ("venture-dungeon-cards.json", ["Clattering Skeletons"]),
            )
        ]
        db = root / "controlled-entry.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", fixtures / "dungeon-cards.json",
                                file, *witnesses], db)
        finish_bound_native_database(cls, db, deck_name="Controlled entry")

    def test_controller_entry_phrases_preserve_count_and_trigger_timing(self):
        from quorune.compiler.public_trigger_conditions import FIXED_PUBLIC_STATE_INTERVENING_CAPABILITY
        from quorune.dungeon_progress import DUNGEON_VENTURE_CAPABILITY
        from quorune.public_history_query_model import PUBLIC_HISTORY_QUERY_CAPABILITY
        from quorune.resolution_conditions import RESOLUTION_CONDITION_CAPABILITY, RESOLUTION_CONDITION_OPERATION

        for name, subject, card_type, amount, event in (
            ("Wandering Troubadour", "a land", "land", 1, "step.begin"),
            ("Park Heights Pegasus", "two or more creatures", "creature", 2, "damage.dealt.self"),
        ):
            with self.subTest(source=name):
                card = self.db.lookup(name, fuzzy=False)
                ir = self.assert_shared_capability_required(card.oracle_id, PUBLIC_HISTORY_QUERY_CAPABILITY)
                self.assertEqual((), ir.material_residuals)
                trigger, = (n for n in ir.faces[0].nodes if n.kind == "triggered_ability")
                self.assertEqual(event, trigger.event)
                self.assertEqual(card.oracle_text.splitlines()[-1], card.oracle_text[trigger.span.start:trigger.span.end])
                phrase = f"you had {subject} enter the battlefield under your control this turn"
                condition = fixed_public_state_condition(phrase, source_name=name)
                self.assertEqual("history_count_at_least", condition.kind.value)
                self.assertEqual(amount, condition.amount)
                query = condition.history_query
                self.assertEqual(("permanent_entered", "controller", (card_type,)),
                                 (query.event, query.relation, query.types_all))
                self.assertIn(PUBLIC_HISTORY_QUERY_CAPABILITY, trigger.capability_dependencies)
                if event == "step.begin":
                    self.assertIn(FIXED_PUBLIC_STATE_INTERVENING_CAPABILITY, trigger.capability_dependencies)
                    self.assertIn(DUNGEON_VENTURE_CAPABILITY, trigger.capability_dependencies)
                else:
                    self.assertNotIn(FIXED_PUBLIC_STATE_INTERVENING_CAPABILITY, trigger.capability_dependencies)
                    self.assertIn(RESOLUTION_CONDITION_CAPABILITY, trigger.capability_dependencies)
                    effect, = trigger.effects
                    self.assertEqual(RESOLUTION_CONDITION_OPERATION, effect["op"])
                    self.assertEqual(condition.to_dict(), effect["condition"])
                    self.assertEqual([{"op": "draw", "player": "$controller", "count": 1, "private": True}],
                                     effect["effects"])
                for altered in (phrase.replace("this turn", "last turn"),
                                phrase.replace("your control", "an opponent's control")):
                    text = card.oracle_text.replace(phrase, altered)
                    bad = compile_oracle_card(record(text, "Creature"), capability_registry=self.registry)
                    self.assertNotEqual("exact", bad.status)
                    self.assertTrue(bad.material_residuals)

    def test_trample_draw_checks_the_second_entry_only_when_the_trigger_resolves(self):
        for flash_seat in "AB":
            with self.subTest(second_entry=flash_seat):
                game = self.session(6034801 + int(flash_seat == "B"))
                source = self.add(game.engine, "Park Heights Pegasus")
                source.acquired_control_turn_count = -1
                ground = self.add(game.engine, "Grizzly Bears", seat="B")
                flyer = self.add(game.engine, "Dragon Hatchling", seat="B")
                first = self.add(game.engine, "Young Wolf", zone="hand")
                flash = self.add(game.engine, "Pouncing Cheetah", seat=flash_seat, zone="hand")
                self.add(game.engine, "Forest")
                for index in range(3):
                    self.add(game.engine, "Forest", seat=flash_seat, ref=f"flash-land-{index}")
                scenario.prepare_checkpoint(self, game, source)
                self.cast(game, "A", first)
                self.assertIsNone(self.resolve(game))
                self.attack(game, [(source, "B")])
                self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
                reject_unchanged(self, game, "pilot:B", {"action_id": "block", "blocks": {ground.ref: source.ref}})
                scenario.accepted_action(self, game.act, "pilot:B", {
                    "action_id": "block", "blocks": {flyer.ref: source.ref},
                })
                self.until(game, lambda s: s.state.pending_decision.kind == "combat.damage")
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "assign_damage", "assignments": [
                    {"source": source.ref, "target": flyer.ref, "amount": 1},
                    {"source": source.ref, "target": "B", "amount": 1},
                ]})
                self.until(game, lambda s: self.trigger_count(s, source) == 1)
                self.assertEqual(39, game.state.players["B"].life)
                self.assertEqual("graveyard", game.state.cards[flyer.object_id].zone)
                self.cast(game, flash_seat, flash)
                self.resolve_top(game)
                self.assertEqual("battlefield", game.state.cards[flash.object_id].zone)
                game = self.replay(game, load=True)
                top = game.state.players["A"].zones["library"][-1]
                hand = list(game.state.players["A"].zones["hand"])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(hand + ([top] if flash_seat == "A" else []), game.state.players["A"].zones["hand"])
                for seat in "BCD":
                    self.assertNotIn(game.state.cards[top].ref, json.dumps(game.packet("pilot:" + seat, full=True)))
                self.replay(game, load=True)

    def test_existing_land_without_a_current_entry_does_not_trigger(self):
        game = self.session(6034803)
        source = self.add(game.engine, "Wandering Troubadour")
        self.add(game.engine, "Forest")
        scenario.prepare_checkpoint(self, game, source)
        self.until(game, lambda s: s.state.step == "end_step")
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertIsNone(game.state.players["A"].dungeon_journey)
        self.replay(game, load=True)

    def test_end_step_rechecks_history_and_ventures_through_one_dungeon(self):
        from quorune.trigger_discovery import public_state_intervening_actual

        game = self.session(6034804)
        observers = [self.add(game.engine, "Wandering Troubadour", ref=f"bard-{n}") for n in range(4)]
        land = self.add(game.engine, "Forest", zone="hand")
        self.add(game.engine, "Swamp", ref="black-left")
        self.add(game.engine, "Swamp", ref="black-right")
        skeletons = self.add(game.engine, "Clattering Skeletons")
        removal = self.add(game.engine, "Murder", zone="hand")
        scenario.prepare_checkpoint(self, game, observers[0], skeletons, removal)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "play-land:" + land.ref})
        self.until(game, lambda s: s.state.step == "end_step")
        if game.state.pending_decision.kind == "trigger.order":
            self._order_triggers(game, 4)
        self.assertEqual([1] * 4, [self.trigger_count(game, source) for source in observers])
        game = self.replay(game, load=True)
        with patch("quorune.trigger_discovery.public_state_intervening_actual",
                   wraps=public_state_intervening_actual) as recheck:
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            self.assertTrue(recheck.called)
        starts = ("lost_mine:0", "mad_mage:0", "tomb:0")
        self.assertEqual(starts, self._room_options(game))
        for actor, room in (("B", "lost_mine:0"), ("A", "undercity:0"), ("A", "lost_mine:6")):
            reject_unchanged(self, game, "pilot:" + actor, {"action_id": "choose", "choice": room})
        self._choose(game, choice="lost_mine:0")
        dungeon_card, = (c for c in game.state.cards.values() if c.object_kind == "dungeon")
        self.assertEqual(("A", "command"), (dungeon_card.owner, dungeon_card.zone))
        self.assertEqual("dungeon-room:lost_mine:0", game.state.stack[-1].semantic_key)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        private = game.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["choice_schema"]["legal_refs"]
        self.assertIsNone(game.packet("pilot:C", full=True)["decision"])
        self._choose(game, cards={"top": private, "bottom": []})
        for options, choice in ((("lost_mine:1", "lost_mine:2"), "lost_mine:1"),
                                (("lost_mine:3", "lost_mine:4"), "lost_mine:4")):
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            self.assertEqual(options, self._room_options(game))
            reject_unchanged(self, game, "pilot:A", {"action_id": "choose", "choice": "lost_mine:0"})
            self._choose(game, choice=choice)
            self.assertEqual(dungeon_card.object_id, game.state.stack[-1].source_object_id)
            self.resolve_top(game)
        self.resolve_top(game)
        final = game.state.stack[-1]
        self.assertEqual("dungeon-room:lost_mine:6", final.semantic_key)
        self.assertEqual(0, game.state.players["A"].dungeon_journey.completed)
        pending = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertNotIn(dungeon_card.object_id, game.state.cards)
        self.assertEqual(1, game.state.players["A"].dungeon_journey.completed)
        self.replay(game, load=True)

        # A new venture before the last room resolves completes the old visit first.
        self.cast(pending, "A", removal, [skeletons.ref])
        self.assertEqual("semantic.choice", self.resolve(pending).kind)
        self.assertEqual(starts, self._room_options(pending))
        self.assertNotIn(dungeon_card.object_id, pending.state.cards)
        self.assertTrue(any(item.ref == final.ref for item in pending.state.stack))
        self._choose(pending, choice="mad_mage:0")
        self.assertIsNone(self.resolve(pending))
        self.assertEqual(1, pending.state.players["A"].dungeon_journey.completed)
        self.replay(pending, load=True)


_ARTIFACT_CONDITIONS = {
    "schema_version": 1,
    "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
    "cards": [
        {
            "oracle_id": "87d734bc-4e4d-4013-91ed-c6bf1dde824e",
            "name": "Spectral Guardian", "mana_cost": "{2}{W}{W}", "cmc": 4.0,
            "type_line": "Creature — Spirit",
            "oracle_text": (
                "As long as this creature is untapped, noncreature artifacts have shroud. (They can't be "
                "the targets of spells or abilities.)"
            ),
            "power": "2", "toughness": "3", "loyalty": None, "defense": None,
            "layout": "normal", "released_at": "1996-10-08", "faces": [],
            "colors": ["W"], "color_identity": ["W"], "keywords": [], "produced_mana": [],
            "legalities": {
                "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal",
                "competitivebrawl": "not_legal", "duel": "legal", "future": "not_legal",
                "gladiator": "not_legal", "historic": "not_legal", "legacy": "legal",
                "modern": "not_legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "not_legal", "paupercommander": "not_legal", "penny": "not_legal",
                "pioneer": "not_legal", "predh": "legal", "premodern": "legal",
                "standard": "not_legal", "standardbrawl": "not_legal", "timeless": "not_legal",
                "tlr": "not_legal", "vintage": "legal",
            },
        },
        {
            "oracle_id": "83d8e98d-ab97-40b1-820a-2d193a5ed261",
            "name": "Hemmer, Fixing What Is Broken", "mana_cost": "{W}{U}", "cmc": 2.0,
            "type_line": "Legendary Creature — Aenar Artificer",
            "oracle_text": (
                "During your turn, Spacecraft you control have hexproof. (They can't be the targets of "
                "spells or abilities your opponents control.)\n"
                "Whenever Hemmer becomes tapped, draw a card, then discard a card."
            ),
            "power": "2", "toughness": "3", "loyalty": None, "defense": None,
            "layout": "normal", "released_at": "2026-11-13", "faces": [],
            "colors": ["U", "W"], "color_identity": ["U", "W"], "keywords": [], "produced_mana": [],
            "legalities": {
                "alchemy": "not_legal", "brawl": "legal", "commander": "legal",
                "competitivebrawl": "legal", "duel": "legal", "future": "legal",
                "gladiator": "legal", "historic": "legal", "legacy": "legal",
                "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "not_legal", "paupercommander": "not_legal", "penny": "legal",
                "pioneer": "legal", "predh": "not_legal", "premodern": "not_legal",
                "standard": "legal", "standardbrawl": "legal", "timeless": "legal",
                "tlr": "legal", "vintage": "legal",
            },
        },
        {
            "oracle_id": "9e4fa592-71f8-4c71-8c91-78e6326cd736",
            "name": "Doctor Doom", "mana_cost": "{4}{B}{B}", "cmc": 6.0,
            "type_line": "Legendary Creature — Human Scientist Villain",
            "oracle_text": (
                "When Doctor Doom enters, create two 3/3 colorless Robot Villain artifact creature tokens "
                "named Doombot.\n"
                "As long as you control an artifact creature or a Plan, Doctor Doom has indestructible.\n"
                "At the beginning of your end step, you draw a card and lose 1 life."
            ),
            "power": "3", "toughness": "3", "loyalty": None, "defense": None,
            "layout": "normal", "released_at": "2026-06-26", "faces": [],
            "colors": ["B"], "color_identity": ["B"], "keywords": [], "produced_mana": [],
            "legalities": {
                "alchemy": "legal", "brawl": "legal", "commander": "legal",
                "competitivebrawl": "legal", "duel": "legal", "future": "legal",
                "gladiator": "legal", "historic": "legal", "legacy": "legal",
                "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "not_legal", "paupercommander": "not_legal", "penny": "legal",
                "pioneer": "legal", "predh": "not_legal", "premodern": "not_legal",
                "standard": "legal", "standardbrawl": "legal", "timeless": "legal",
                "tlr": "not_legal", "vintage": "legal",
            },
        },
    ],
    "rulings": [],
}


class ConditionalArtifactGrantTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fixture_db_support import write_fixture_card_subset

        cls.temporary = tempfile.TemporaryDirectory()
        root = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        shared = json.loads((fixtures / "shared-card-records.json").read_bytes())["cards"]
        support = [shared[name] for name in (
            "Plains", "Island", "Swamp", "Icy Manipulator", "Sol Ring", "Ornithopter",
            "Steal Artifact", "Ensoul Artifact", "Humble", "Glorious Anthem",
        )]
        source = root / "artifact-conditions.json"
        source.write_text(json.dumps({
            **_ARTIFACT_CONDITIONS, "cards": [*_ARTIFACT_CONDITIONS["cards"], *support],
        }), encoding="utf-8")
        craft = write_fixture_card_subset(fixtures, root, "mixed-permanent-target-cards.json",
                                          ["Generic Mixed Target Spacecraft"])
        plan = write_fixture_card_subset(fixtures, root, "p2-support-catalog.json", ["Claim the Kingdom"])
        path = root / "artifact-conditions.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", source, craft, plan], path)
        finish_bound_native_database(cls, path, deck_name="Conditional artifact grants")

    def test_pinned_abilities_bind_their_live_queries_and_reject_adjacent_unowned_grammar(self):
        cases = (
            ("Spectral Guardian", "source_matches_query", "target.protection.shroud_permanent",
             "noncreature artifacts", "noncreature artifacts with secret counters"),
            ("Hemmer, Fixing What Is Broken", "controller_turn", "target.protection.hexproof_permanent",
             "Spacecraft you control", "Spacecraft you controlled last turn"),
            ("Doctor Doom", "any", "permanent.indestructible.ordinary",
             "or a Plan", "or a Plan card in your hand"),
        )
        for index, (name, kind, capability, phrase, neighbor) in enumerate(cases):
            with self.subTest(name=name):
                game = self.session(61135300 + index)
                source = self.add(game.engine, name)
                card = self.db.by_oracle_id(source.oracle_id)
                self.assertEqual(_ARTIFACT_CONDITIONS["cards"][index]["oracle_id"], card.oracle_id)
                compiled = compile_oracle_card(card, capability_registry=self.registry,
                                               capability_profile="commander_review")
                self.assertEqual("exact", compiled.status, compiled.material_residuals)
                self.assertFalse(compiled.material_residuals)
                face, = compiled.faces
                self.assertEqual(card.oracle_text.splitlines(), [node.text for node in face.nodes])
                for node in face.nodes:
                    self.assertEqual(node.text, card.oracle_text[node.span.start:node.span.end])
                static, = (node for node in face.nodes if "continuous.characteristics.fixed_public_state"
                           in node.capability_dependencies)
                self.assertIn(capability, static.capability_dependencies)
                descriptor, = static.handlers
                condition = FixedPublicStateConditionSpec.from_dict(descriptor["source_condition"])
                self.assertEqual(kind, condition.kind.value)
                target = descriptor["target"]
                if kind == "any":
                    self.assertEqual("source", target["kind"])
                    self.assertEqual([1, 1], [term.amount for term in condition.terms])
                    self.assertEqual([(("artifact", "creature"), ()), (("enchantment",), ("plan",))],
                                     [(term.quantity.query.types_all, term.quantity.query.subtypes_all)
                                      for term in condition.terms])
                else:
                    query = ObjectQuerySpec.from_dict(target["predicate"])
                    self.assertEqual(("artifact",), query.types_all)
                    if kind == "controller_turn":
                        self.assertEqual("source_controller", target["target_controller"])
                        self.assertEqual(("spacecraft",), query.subtypes_all)
                        self.assertFalse(query.excluded_types)
                    else:
                        self.assertIs(False, condition.predicate.state_predicate.tapped)
                        self.assertEqual("any", target["target_controller"])
                        self.assertEqual(("creature",), query.excluded_types)
                self.assert_closed(game, source)
                status = card_semantic_status(card, game.engine.semantics, db=self.db,
                    capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("fully_playable", status["status"], status["unresolved"])
                changed = replace(card, oracle_text=card.oracle_text.replace(phrase, neighbor))
                rejected = compile_oracle_card(changed, capability_registry=self.registry,
                                               capability_profile="commander_review")
                self.assertTrue(rejected.material_residuals)

    def lands(self, game, seat, symbols):
        basics = {"W": "Plains", "U": "Island", "B": "Swamp", "G": "Forest"}
        for i, color in enumerate(symbols):
            self.add(game.engine, basics[color], seat=seat, ref=f"payment-{seat}-{i}")

    def cast_resolved(self, game, seat, spell, *targets):
        self.cast_for(game, seat, spell, [target.ref for target in targets])
        self.assertIsNone(self.resolve(game))

    def check_targets(self, game, seat, spell, *, legal, denied):
        self.priority(game, seat)
        offer = self.action(game, seat, game.state.cards[spell.object_id])
        refs = offer["target_schema"]["legal_refs"]
        for card in legal:
            self.assertIn(card.ref, refs)
        for card in denied:
            self.assertNotIn(card.ref, refs)
            reject_unchanged(self, game, "pilot:" + seat, {
                "action_id": offer["id"], "pay": "auto", "targets": [card.ref],
            })

    def tap_with_manipulator(self, game, device, target):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        ability, = (row for row in actions if row["id"].startswith("activate:" + device.ref + ":"))
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": ability["id"], "pay": "auto", "targets": [target.ref],
        })

    def test_untapped_guardian_shrouds_all_noncreature_artifacts_as_tap_type_and_abilities_change(self):
        game = self.session(61135310)
        guardian = self.add(game.engine, "Spectral Guardian")
        device = self.add(game.engine, "Icy Manipulator")
        ring = self.add(game.engine, "Sol Ring", seat="B")
        creature = self.add(game.engine, "Ornithopter", seat="B")
        removal = self.add(game.engine, "Disenchant", zone="hand")
        reply = self.add(game.engine, "Disenchant", seat="B", zone="hand", ref="other-removal")
        animate = self.add(game.engine, "Ensoul Artifact", zone="hand")
        wake = self.add(game.engine, "Generic Bound Growth", zone="hand")
        suppress = self.add(game.engine, "Humble", zone="hand")
        self.lands(game, "A", "WWWWWWUUUGGGG")
        self.lands(game, "B", "WW")
        scenario.prepare_checkpoint(self, game, guardian)
        self.check_targets(game, "A", removal, legal=[creature], denied=[device, ring])
        self.tap_with_manipulator(game, device, guardian)
        self.check_targets(game, "B", reply, legal=[creature], denied=[device, ring])
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[guardian.object_id].tapped)
        self.check_targets(game, "A", removal, legal=[device, ring, creature], denied=[])
        self.cast_resolved(game, "A", animate, ring)
        self.cast_resolved(game, "A", wake, guardian)
        game = self.replay(game, load=True)
        self.assertFalse(game.state.cards[guardian.object_id].tapped)
        self.assertIn("Creature", game.engine._effective_card_data(game.state.cards[ring.object_id])["type_line"])
        self.check_targets(game, "A", removal, legal=[ring, creature], denied=[device])
        self.cast_resolved(game, "A", suppress, guardian)
        self.assertFalse(game.state.cards[guardian.object_id].tapped)
        self.check_targets(game, "A", removal, legal=[device, ring, creature], denied=[])
        self.cast_resolved(game, "A", removal, device)
        self.assertEqual("graveyard", game.state.cards[device.object_id].zone)
        self.replay(game, load=True)

    def test_hemmer_tracks_current_spacecraft_control_turn_and_private_tap_looting(self):
        game = self.session(61135311)
        source = self.add(game.engine, "Hemmer, Fixing What Is Broken", zone="hand")
        own = self.add(game.engine, "Generic Mixed Target Spacecraft", ref="own-craft")
        other = self.add(game.engine, "Generic Mixed Target Spacecraft", seat="B", ref="foreign-craft")
        device = self.add(game.engine, "Icy Manipulator")
        theft = self.add(game.engine, "Steal Artifact", zone="hand")
        animate = self.add(game.engine, "Ensoul Artifact", zone="hand")
        top = self.add(game.engine, "Generic Bound Growth", zone="library", ref="private-hemmer-draw")
        answer = self.add(game.engine, "Disenchant", seat="B", zone="hand")
        self.lands(game, "A", "WUUUUUUUU")
        self.lands(game, "B", "WW")
        scenario.prepare_checkpoint(self, game, source)
        self.cast_resolved(game, "A", source)
        self.assertNotIn("Creature", game.engine._effective_card_data(own)["type_line"])
        self.check_targets(game, "A", theft, legal=[own, other], denied=[])
        self.cast_for(game, "A", theft, [other.ref])
        self.check_targets(game, "B", answer, legal=[other, device], denied=[own])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("A", game.state.cards[other.object_id].controller)
        self.cast_resolved(game, "A", animate, own)
        self.assertIn("Creature", game.engine._effective_card_data(game.state.cards[own.object_id])["type_line"])
        before = set(game.state.players["A"].zones["hand"])
        self.tap_with_manipulator(game, device, source)
        self.check_targets(game, "B", answer, legal=[device], denied=[own, other])
        self.resolve_top(game)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual(1, self.trigger_count(game, source))
        decision = self.resolve(game)
        self.assertEqual(("choice.apnap", ["pilot:A"]), (decision.kind, game.pending_principals()))
        drawn, = set(game.state.players["A"].zones["hand"]) - before
        self.assertEqual(top.object_id, drawn)
        game = self.replay(game, load=True)
        private = game.state.cards[drawn].ref
        for seat in "ABCD":
            packet = packet_without_decision_capability(game.packet("pilot:" + seat, full=True))
            self.assertEqual(seat == "A", private in json.dumps(packet))
        command = {"action_id": "choose", "cards": [private]}
        reject_unchanged(self, game, "pilot:B", command)
        reject_unchanged(self, game, "pilot:A", {"action_id": "choose", "cards": []})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before, set(game.state.players["A"].zones["hand"]))
        self.assertEqual("graveyard", game.state.cards[drawn].zone)
        self.assertIn("hexproof", game.engine._combat_keywords(game.state.cards[other.object_id]))
        self.until(game, lambda s: s.state.active_player == "B" and s.state.step == "upkeep")
        self.check_targets(game, "B", answer, legal=[own, other, device], denied=[])
        self.cast_resolved(game, "B", answer, own)
        self.assertEqual("graveyard", game.state.cards[own.object_id].zone)
        self.replay(game, load=True)

    def test_doom_uses_one_artifact_creature_both_named_tokens_and_its_own_end_step(self):
        game = self.session(61135312)
        source = self.add(game.engine, "Doctor Doom", zone="hand")
        self.add(game.engine, "Sol Ring")
        self.add(game.engine, "Grizzly Bears")
        self.add(game.engine, "Ornithopter", seat="B")
        self.add(game.engine, "Claim the Kingdom", seat="B")
        destroy = self.add(game.engine, "Murder", seat="B", zone="hand")
        bounce = [self.add(game.engine, "Unsummon", seat="B", zone="hand", ref=f"bounce-{i}") for i in range(2)]
        self.lands(game, "A", "BBBBBB")
        self.lands(game, "B", "BBBUUU")
        scenario.prepare_checkpoint(self, game, source)
        self.cast_for(game, "A", source)
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertNotIn("indestructible", game.engine._combat_keywords(game.state.cards[source.object_id]))
        self.assertIsNone(self.resolve(game))
        bots = [c for c in game.state.cards.values() if c.zone == "battlefield" and c.is_token]
        self.assertEqual(2, len(bots))
        self.assertEqual(1, len({bot.zone_timestamp for bot in bots}))
        for bot in bots:
            self.assertEqual(("Doombot", "A", "A"), (bot.printed_name, bot.owner, bot.controller))
            data = game.engine._copyable_characteristics(bot)
            self.assertEqual("Token Artifact Creature — Robot Villain", data["type_line"])
            self.assertEqual(("3", "3", []), (data["power"], data["toughness"], list(data["colors"])))
        self.assertIn("indestructible", game.engine._combat_keywords(game.state.cards[source.object_id]))
        self.cast_resolved(game, "B", destroy, source)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        game = self.replay(game, load=True)
        for i, (spell, bot) in enumerate(zip(bounce, bots, strict=True)):
            self.cast_resolved(game, "B", spell, bot)
            self.assertNotIn(bot.object_id, game.state.players["A"].zones["battlefield"])
            self.assertEqual(i == 0, "indestructible" in game.engine._combat_keywords(game.state.cards[source.object_id]))
        hand = len(game.state.players["A"].zones["hand"])
        self.until(game, lambda s: s.state.step == "end_step")
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(hand + 1, len(game.state.players["A"].zones["hand"]))
        self.assertEqual([39, 40, 40, 40], [game.state.players[seat].life for seat in "ABCD"])
        self.replay(game, load=True)

    def test_doom_controlled_plan_alone_protects_until_departure_and_foreign_end_step_does_not_draw(self):
        game = self.session(61135313)
        source = self.add(game.engine, "Doctor Doom")
        plan = self.add(game.engine, "Claim the Kingdom")
        self.add(game.engine, "Glorious Anthem")
        destroy_plan = self.add(game.engine, "Disenchant", seat="B", zone="hand")
        destroy_creature = self.add(game.engine, "Murder", seat="B", zone="hand")
        self.lands(game, "B", "WWWBBBB")
        scenario.prepare_checkpoint(self, game, source, actor="B", active="B")
        self.assertIn("indestructible", game.engine._combat_keywords(game.state.cards[source.object_id]))
        hand = len(game.state.players["A"].zones["hand"])
        self.until(game, lambda s: s.state.step == "end_step")
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertEqual((hand, 40), (len(game.state.players["A"].zones["hand"]), game.state.players["A"].life))
        self.cast_resolved(game, "B", destroy_plan, plan)
        self.assertEqual("graveyard", game.state.cards[plan.object_id].zone)
        self.assertNotIn("indestructible", game.engine._combat_keywords(game.state.cards[source.object_id]))
        self.cast_resolved(game, "B", destroy_creature, source)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.replay(game, load=True)


_UPKEEP_HAND_FIXTURE = {
    "schema_version": 1,
    "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
    "cards": [
        {
            "oracle_id": "939a0cdf-b5e8-4d7d-adb3-f7b2fd7aab8f",
            "name": "Scalding Tongs", "mana_cost": "{2}", "cmc": 2.0, "type_line": "Artifact",
            "oracle_text": (
                "At the beginning of your upkeep, if you have three or fewer cards in hand, this artifact "
                "deals 1 damage to target opponent or planeswalker."
            ),
            "power": None, "toughness": None, "loyalty": None, "defense": None,
            "layout": "normal", "released_at": "1997-10-14", "faces": [],
            "colors": [], "color_identity": [], "keywords": [], "produced_mana": [],
            "legalities": {
                "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal",
                "competitivebrawl": "not_legal", "duel": "legal", "future": "not_legal",
                "gladiator": "not_legal", "historic": "not_legal", "legacy": "legal",
                "modern": "not_legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "not_legal", "paupercommander": "not_legal", "penny": "not_legal",
                "pioneer": "not_legal", "predh": "legal", "premodern": "legal",
                "standard": "not_legal", "standardbrawl": "not_legal", "timeless": "not_legal",
                "tlr": "legal", "vintage": "legal",
            },
        },
        {
            "oracle_id": "afee3422-5490-411b-a36e-82e447c1bd0f",
            "name": "Imaginary Pet", "mana_cost": "{1}{U}", "cmc": 2.0, "type_line": "Creature — Illusion",
            "oracle_text": (
                "At the beginning of your upkeep, if you have a card in hand, return this creature to its "
                "owner's hand."
            ),
            "power": "4", "toughness": "4", "loyalty": None, "defense": None,
            "layout": "normal", "released_at": "1998-10-12", "faces": [],
            "colors": ["U"], "color_identity": ["U"], "keywords": [], "produced_mana": [],
            "legalities": {
                "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal",
                "competitivebrawl": "not_legal", "duel": "legal", "future": "not_legal",
                "gladiator": "not_legal", "historic": "not_legal", "legacy": "legal",
                "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "not_legal", "paupercommander": "not_legal", "penny": "legal",
                "pioneer": "not_legal", "predh": "legal", "premodern": "legal",
                "standard": "not_legal", "standardbrawl": "not_legal", "timeless": "not_legal",
                "tlr": "legal", "vintage": "legal",
            },
        },
    ],
    "rulings": [
        {
            "oracle_id": "939a0cdf-b5e8-4d7d-adb3-f7b2fd7aab8f",
            "published_at": "2004-10-04", "source": "wotc",
            "comment": (
                "It checks the number of cards in your hand at the beginning of upkeep and does not "
                "trigger at all if you have more than three. It checks again on resolution and does not "
                "deal damage unless you still have 3 or fewer cards."
            ),
        },
        {
            "oracle_id": "939a0cdf-b5e8-4d7d-adb3-f7b2fd7aab8f",
            "published_at": "2004-10-04", "source": "wotc",
            "comment": (
                "You target one opposing player each time the ability triggers."
            ),
        },
        {
            "oracle_id": "afee3422-5490-411b-a36e-82e447c1bd0f",
            "published_at": "2005-08-01", "source": "wotc",
            "comment": (
                "Imaginary Pet’s ability triggers only if you have cards in your hand as your upkeep "
                "begins, and the ability checks again as it resolves. If your hand is empty at both those "
                "times, Imaginary Pet stays on the battlefield."
            ),
        },
    ],
}


class UpkeepHandConditionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fixture_db_support import write_fixture_card_subset

        cls.temporary = tempfile.TemporaryDirectory()
        root = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        shared = json.loads((fixtures / "shared-card-records.json").read_bytes())["cards"]
        support = [shared[name] for name in (
            "Plains", "Mountain", "Island", "Shock", "Inspiration", "Cloudshift", "Jace Beleren",
        )]
        copier = write_fixture_card_subset(fixtures, root, "fixed-qualified-stack-copy-cards.json",
                                           ["Strionic Resonator"])
        file = root / "upkeep-hand.json"
        file.write_text(json.dumps({
            **_UPKEEP_HAND_FIXTURE, "cards": [*_UPKEEP_HAND_FIXTURE["cards"], *support],
        }), encoding="utf-8")
        path = root / "upkeep-hand.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", copier, file], path)
        finish_bound_native_database(cls, path, deck_name="Controller hand thresholds")

    def trim_hand(self, game, size, seat="A"):
        hand = game.state.players[seat].zones["hand"]
        for oid in tuple(hand)[size:]:
            game.engine.move_card(oid, "library", log=False)
        self.assertEqual(size, len(game.state.players[seat].zones["hand"]))

    def test_each_source_preserves_its_upkeep_threshold_and_independent_result(self):
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        cases = (
            ("Scalding Tongs", "you have three or fewer cards in hand", "controller_hand_count_at_most", 3),
            ("Imaginary Pet", "you have a card in hand", "controller_hand_count_at_least", 1),
        )
        for index, (name, clause, kind, amount) in enumerate(cases):
            with self.subTest(name=name):
                game = self.session(731500 + index)
                source = self.add(game.engine, name)
                card = self.db.by_oracle_id(source.oracle_id)
                self.assertEqual(_UPKEEP_HAND_FIXTURE["cards"][index]["oracle_id"], card.oracle_id)
                ir = compile_oracle_card(card, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                node, = ir.faces[0].nodes
                self.assertEqual(card.oracle_text, node.text)
                self.assertEqual(node.text, card.oracle_text[node.span.start:node.span.end])
                self.assertEqual(("step.begin", "battlefield"), (node.event, node.active_zone))
                self.assertIn("trigger.condition.fixed_public_state", node.capability_dependencies)
                self.assertIn("intervening_condition", node.runtime_coverage)
                fact, = (term for term in node.event_condition["all"] if term.get("field") == "fixed_public_state_condition")
                test = FixedPublicStateConditionSpec.from_dict(fact["condition"])
                self.assertEqual((kind, amount), (test.kind.value, test.amount))
                self.assertEqual(test, fixed_public_state_condition(clause, source_name=name))
                effect, = node.effects
                if name == "Scalding Tongs":
                    previous = "you have five or more cards in hand"
                    self.assertIn("target.revalidate_resolution", node.capability_dependencies)
                    self.assertIn("damage.source.stack_current_or_lki", node.capability_dependencies)
                    self.assertEqual(("damage", "$source", "$target.0", 1),
                                     (effect["op"], effect["source"], effect["target"], effect["amount"]))
                    self.assertEqual(("player_or_planeswalker", "opponent", 1),
                                     tuple(node.target_schema[key] for key in ("predicate", "player_relation", "count")))
                else:
                    previous = "you control seven or more permanents"
                    self.assertIsNone(node.target_schema)
                    self.assertIn("permanent.return.owner_hand", node.capability_dependencies)
                    self.assertEqual({"op": "bounce", "card": "$source.zone_object"}, effect)
                    activation = replace(card, oracle_text="{U}: Return this creature to its owner's hand.")
                    unchanged = compile_oracle_card(activation, **options)
                    self.assertEqual("exact", unchanged.status, unchanged.material_residuals)
                    ability, = unchanged.faces[0].nodes
                    self.assertEqual(({"op": "bounce", "card": "$source"},), ability.effects)
                sibling = replace(card, oracle_text=card.oracle_text.replace(clause, previous))
                control = compile_oracle_card(sibling, **options)
                self.assertEqual("exact", control.status, control.material_residuals)
                existing, = control.faces[0].nodes
                self.assertEqual((existing.effects, existing.target_schema), (node.effects, node.target_schema))
                self.assert_closed(game, source)
                status = card_semantic_status(card, game.engine.semantics, db=self.db, **options)
                self.assertEqual("fully_playable", status["status"], status["unresolved"])
                for qualifier in ("you have exactly three cards in hand", "you have a creature card in hand"):
                    changed = replace(card, oracle_text=card.oracle_text.replace(clause, qualifier))
                    self.assertTrue(compile_oracle_card(changed, **options).material_residuals, qualifier)

    def test_three_or_fewer_prompts_once_for_an_opponent_or_any_planeswalker_and_four_never_triggers(self):
        for size in (0, 3, 4):
            with self.subTest(size=size):
                game = self.session(731510 + size)
                source = self.add(game.engine, "Scalding Tongs")
                walker = self.add(game.engine, "Jace Beleren")
                walker.counters["loyalty"] = 3
                creature = self.add(game.engine, "Grizzly Bears", seat="B")
                self.trim_hand(game, min(size, 3))
                if size == 4:
                    spend = self.add(game.engine, "Shock", zone="hand")
                    self.add(game.engine, "Mountain")
                self.assert_closed(game, source)
                self.enter_owner_upkeep(game)
                if size == 4:
                    self.assertEqual("priority", game.state.pending_decision.kind)
                    self.assertEqual(0, self.trigger_count(game, source))
                    self.cast_for(game, "A", spend, ["C"])
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual(3, len(game.state.players["A"].zones["hand"]))
                    self.assertEqual(0, self.trigger_count(game, source))
                else:
                    self.assertEqual(("semantic.target", ["pilot:A"]),
                                     (game.state.pending_decision.kind, game.pending_principals()))
                    for wrong in ([], ["A"], [creature.ref], ["B", "C"]):
                        reject_unchanged(self, game, "pilot:A", {"action_id": "choose", "targets": wrong})
                    game = self.replay(game, load=True)
                    self.target(game, "A", ["B" if size == 0 else walker.ref])
                    self.assertEqual(1, self.trigger_count(game, source))
                    self.assertIsNone(self.resolve(game))
                self.assertEqual(39 if size == 0 else 40, game.state.players["B"].life)
                self.assertEqual(2 if size == 3 else 3, game.state.cards[walker.object_id].counters["loyalty"])
                self.replay(game, load=True)

    def test_copied_tongs_deals_one_then_a_private_draw_turns_off_the_original(self):
        game = self.session(731520)
        self.trim_hand(game, 3)
        source = self.add(game.engine, "Scalding Tongs")
        copier = self.add(game.engine, "Strionic Resonator")
        draw = self.add(game.engine, "Inspiration", seat="B", zone="hand")
        top = [self.add(game.engine, "Generic Bound Growth", zone="library", ref=f"private-upkeep-{i}") for i in range(2)]
        for seat, count in (("A", 2), ("B", 4)):
            for i in range(count):
                self.add(game.engine, "Island", seat=seat, ref=f"mana-{seat}-{i}")
        for card in (source, copier, draw):
            self.assert_closed(game, card)
        self.enter_owner_upkeep(game)
        self.target(game, "A", ["B"])
        original, = game.state.stack
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        ability, = (row for row in actions if row["id"].startswith(f"activate:{copier.ref}:"))
        scenario.accepted_action(self, game.act, "pilot:A",
            {"action_id": ability["id"], "targets": [original.ref], "pay": "auto"})
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        command = {"action_id": "choose", "targets": ["C"]}
        reject_unchanged(self, game, "pilot:C", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.resolve_top(game)
        self.assertEqual([original.ref], [item.ref for item in game.state.stack])
        self.assertEqual(39, game.state.players["C"].life)
        self.cast_for(game, "B", draw, ["A"])
        self.resolve_top(game)
        self.assertEqual(5, len(game.state.players["A"].zones["hand"]))
        game = self.replay(game, load=True)
        for seat in "ABCD":
            packet = packet_without_decision_capability(game.packet("pilot:" + seat, full=True))
            for card in top:
                self.assertEqual("A" == seat, card.ref in json.dumps(packet))
        self.assertIsNone(self.resolve(game))
        self.assertEqual([40, 40, 39, 40], [game.state.players[seat].life for seat in "ABCD"])
        self.assertTrue(any(event.code == "stack.trigger.removed" and event.details.get("stack") == original.ref
                            and event.details.get("reason") == "intervening_condition_false" for event in game.state.events))
        self.replay(game, load=True)

    def test_pet_needs_a_nonempty_hand_at_both_times_and_does_not_follow_a_blink(self):
        for index, case in enumerate(("empty", "one", "several", "last card", "blink")):
            with self.subTest(case=case):
                game = self.session(731530 + index)
                source = self.add(game.engine, "Imaginary Pet")
                self.trim_hand(game, {"empty": 0, "one": 1, "several": 4, "last card": 0, "blink": 1}[case])
                if case in ("last card", "blink"):
                    instant, land = ("Shock", "Mountain") if case == "last card" else ("Cloudshift", "Plains")
                    reply = self.add(game.engine, instant, zone="hand")
                    self.add(game.engine, land)
                self.assert_closed(game, source)
                self.enter_owner_upkeep(game)
                self.assertEqual(0 if case == "empty" else 1, self.trigger_count(game, source))
                self.assertEqual("priority", game.state.pending_decision.kind)
                if case in ("last card", "blink"):
                    original = source.logical_object_id
                    self.cast_for(game, "A", reply, ["B" if case == "last card" else source.ref])
                    self.resolve_top(game)
                    self.assertEqual(0 if case == "last card" else 1, len(game.state.players["A"].zones["hand"]))
                    if case == "blink":
                        self.assertNotEqual(original, game.state.cards[source.object_id].logical_object_id)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("hand" if case in ("one", "several") else "battlefield",
                                 game.state.cards[source.object_id].zone)
                if case == "last card":
                    self.assertTrue(any(event.code == "stack.trigger.removed"
                                        and event.details.get("reason") == "intervening_condition_false"
                                        for event in game.state.events))
                self.replay(game, load=True)

    def test_borrowed_pet_checks_controller_hand_returns_to_owner_and_ignores_other_upkeeps(self):
        game = self.session(731540)
        self.trim_hand(game, 1)
        self.trim_hand(game, 0, seat="B")
        pet = self.add(game.engine, "Imaginary Pet", seat="B", zone="hand")
        game.engine.move_card(pet.object_id, "battlefield", controller="A", log=False)
        other = self.add(game.engine, "Scalding Tongs", seat="B")
        self.assert_closed(game, pet)
        self.enter_owner_upkeep(game)
        self.assertEqual((1, 0), (self.trigger_count(game, pet), self.trigger_count(game, other)))
        self.assertIsNone(self.resolve(game))
        self.assertEqual([pet.object_id], game.state.players["B"].zones["hand"])
        self.assertNotIn(pet.object_id, game.state.players["A"].zones["hand"])
        self.replay(game, load=True)


if __name__ == '__main__':
    unittest.main()
