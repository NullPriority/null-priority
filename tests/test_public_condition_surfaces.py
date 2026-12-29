from __future__ import annotations

import scenario_protocol_fixture as scenario
from pathlib import Path
from collections.abc import Mapping
from dataclasses import replace
import json
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from runtime_assertion_support import assert_rejected_action_preserves_state_hash as reject_unchanged
import test_dungeon_progress as dungeon
from quorune.rules.capabilities import load_default_capability_registry
from quorune.engine import TURN_STEPS
from quorune.haste import summoning_sickness_prohibits_attack
from quorune.compiler.public_state_queries import fixed_public_state_condition
from quorune.compiler.public_condition_surfaces import fixed_condition_subject_extension
from quorune.oracle_ir import compile_oracle_card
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


if __name__ == '__main__':
    unittest.main()
