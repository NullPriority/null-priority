"""Pinned Chalice rules: source counters matter at cast time only."""
from quorune.rules.capabilities import read_capability_registry_document
from dataclasses import replace
from types import SimpleNamespace
from pathlib import Path
import json,tempfile,unittest
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.oracle_ir import compile_oracle_card,register_generated_programs
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.source_counter_cast_value import SourceCounterCastValueSpec,source_counter_cast_runtime_dependencies,CAPABILITY
from scripts.build_test_database import build_fixture_database
import test_target_recipient_results as recipients
from native_database_fixture import native_database_teardown
FIXTURE=ROOT/'tests/fixtures/source-counter-cast-value-cards.json'

class SourceCounterCastValueModelTests(unittest.TestCase):
    def test_current_numeric_facts_distinguish_zero_and_missing_information(self):
        spec=SourceCounterCastValueSpec('charge');source=SimpleNamespace(counters={})
        self.assertTrue(spec.matches(source,{'mana_value':0}));self.assertFalse(spec.matches(source,{'mana_value':1}))
        source.counters['charge']=3;self.assertTrue(spec.matches(source,{'mana_value':3}));self.assertFalse(spec.matches(source,{'mana_value':2}))
        for value in (None,True,-1,float('nan'),float('inf')):
            with self.assertRaises(ValueError):spec.matches(source,{'mana_value':value})
    def test_closed_condition_keeps_concrete_runtime_owner_without_annotations(self):
        spec=SourceCounterCastValueSpec('charge');self.assertEqual(spec,SourceCounterCastValueSpec.from_condition(spec.condition()))
        for change in ({'counter':''},{'schema_version':True},{'value':1},{'extra':True}):
            with self.assertRaises(ValueError):SourceCounterCastValueSpec.from_condition({**spec.condition(),**change})
        fields=dict(event='spell.cast',active_zone='battlefield',event_condition=spec.condition())
        self.assertIn(CAPABILITY,source_counter_cast_runtime_dependencies(SimpleNamespace(**fields)))
        for change in ({'event':'spell.cast_or_copy'},{'active_zone':'stack'}):
            with self.assertRaises(ValueError):source_counter_cast_runtime_dependencies(SimpleNamespace(**{**fields,**change}))

    def test_nonmatching_comparison_omission_is_killed(self):
        from unittest.mock import patch
        spec=SourceCounterCastValueSpec('charge');source=SimpleNamespace(counters={'charge':1})
        def witness():self.assertFalse(spec.matches(source,{'mana_value':2}))
        witness()
        with patch.object(SourceCounterCastValueSpec,'matches',return_value=True),self.assertRaises(AssertionError):witness()

class SourceCounterCastValueCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'source-counter.sqlite3'
        build_fixture_database([FIXTURE],path);cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
    tearDownClass = native_database_teardown()
    def test_actual_chalice_has_normal_complete_admission_and_runtime_minimum(self):
        from quorune.semantics import SemanticRegistry
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime,bind_semantic_program_runtime
        c=self.db.lookup('Chalice of the Void');ir=compile_oracle_card(c,capability_registry=self.registry,capability_profile='commander_review');self.assertEqual('exact',ir.status,ir.material_residuals)
        semantics=SemanticRegistry();register_generated_programs(self.db,semantics,[c],trust_level='provisional',capability_registry=self.registry,capability_profile='commander_review',promote_exact_runtime_handlers=True,promote_exact_trigger_programs=True,promote_exact_effect_programs=True,promote_exact_capability_declarations=True)
        p=compile_best_available_card_program(self.db,c,semantic_registry=semantics,capability_registry=self.registry,capability_profile='commander_review');bound=bind_card_program_runtime(p,capability_registry=self.registry,profile='commander_review');self.assertTrue(bound['strict_capability_ready'],bound['blockers'])
        trigger=next(p for p in semantics.programs_for_oracle(c.oracle_id) if CAPABILITY in p.capability_dependencies and p.event=='spell.cast')
        deps=tuple(c for c in trigger.capability_dependencies if c!=CAPABILITY);altered=replace(trigger,coverage=(),handlers=(),capability_dependencies=deps,capability_closure=self.registry.closure(deps,profile='commander_review').to_dict())
        result=bind_semantic_program_runtime(altered,capability_registry=self.registry,profile='commander_review');self.assertFalse(result['strict']);self.assertTrue(any(CAPABILITY in b for b in result['blockers']))

    def test_genuine_source_counter_owner_withdrawal_keeps_unrelated_complete_spells(self):
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import build_index,discover_tests
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        next(r for r in raw['capabilities'] if r['id']==CAPABILITY).update(status='blocked',blockers=['counter comparison owner withdrawn'])
        reg=CapabilityRegistry(raw);idx=build_index(registry_value=raw,declaration_source=read_evidence_document(ROOT/'platform/capability-evidence-declarations.json'),discovered_test_ids=set(discover_tests(ROOT).values()))
        reg.mark_evidence_verified(validate_capability_evidence_index(idx,registry=reg))
        self.assertNotEqual('exact',compile_oracle_card(self.db.lookup('Chalice of the Void'),capability_registry=reg,capability_profile='commander_review').status)
        for name in ('Memnite','Raise the Alarm'):
            self.assertEqual('exact',compile_oracle_card(self.db.lookup(name),capability_registry=reg,capability_profile='commander_review').status)

class SourceCounterCastValueNativeTests(InheritedNativeFixture,unittest.TestCase):
    reject=recipients.TargetRecipientNativeTests.reject
    finish=recipients.TargetRecipientNativeTests.finish
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'source-counter-native.sqlite3'
        build_fixture_database([FIXTURE],path);cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Source counter comparison',[DeckEntry('Sliver Hivelord',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Sliver Hivelord'])
    def cast_x(self,s,source,x,*,reserve=None):
        self.priority(s,'A');action=self.action(s,'A',source);command={'action_id':action['id'],'x':x,'pay':'auto','reserve':reserve or {}}
        self.reject(s,'D',command);result=s.act('pilot:A',command);self.assertTrue(result.ok,result.summary)
    def test_actual_chalice_zero_does_not_counter_own_cast_then_counters_zero_value_creature(self):
        s=self.session(2023100);source=self.add(s.engine,'Chalice of the Void',zone='hand');spell=self.add(s.engine,'Memnite',zone='hand')
        private=self.add(s.engine,'Counterspell',seat='C',zone='hand',ref='counter-zero-private')
        self.assert_closed(s,source);self.prepare(s);self.checkpoint(s);self.cast_x(s,source,0)
        self.assertEqual(1,len(s.state.stack));self.assertIsNone(self.resolve(s));self.assertEqual('battlefield',s.state.cards[source.object_id].zone)
        self.assertEqual(0,s.state.cards[source.object_id].counters.get('charge',0));self.cast_for(s,'A',spell)
        self.assertIsNone(self.resolve(s));self.assertEqual('graveyard',s.state.cards[spell.object_id].zone);self.finish(s,private)
    def test_actual_chalice_counters_any_caster_and_ignores_nonmatching_spell(self):
        s=self.session(2023110);source=self.add(s.engine,'Chalice of the Void',zone='hand')
        own=self.add(s.engine,'Shock',zone='hand');foreign=self.add(s.engine,'Shock',seat='B',zone='hand',ref='counter-foreign-shock')
        miss=self.add(s.engine,'Raise the Alarm',seat='B',zone='hand');private=self.add(s.engine,'Counterspell',seat='C',zone='hand',ref='counter-one-private')
        s.state.players['B'].mana_pool.update({'R':1,'C':1,'W':1});self.prepare(s,mana={'C':2,'R':1});self.checkpoint(s)
        self.cast_x(s,source,1,reserve={'R':1});self.assertIsNone(self.resolve(s));self.assertEqual(1,s.state.cards[source.object_id].counters.get('charge'))
        self.cast_for(s,'A',own,['D']);self.assertIsNone(self.resolve(s));self.cast_for(s,'B',foreign,['D'],reserve={'C':1,'W':1});self.assertIsNone(self.resolve(s))
        self.assertEqual(40,s.state.players['D'].life);self.cast_for(s,'B',miss);self.assertIsNone(self.resolve(s))
        self.assertEqual(2,len([c for c in s.state.cards.values() if c.zone=='battlefield' and c.controller=='B' and not c.is_card_object]));self.finish(s,private)
    def test_actual_counter_change_and_source_departure_do_not_cancel_already_created_trigger(self):
        s=self.session(2023120);source=self.add(s.engine,'Chalice of the Void',zone='hand');tap=self.add(s.engine,'Coretapper')
        spell=self.add(s.engine,'Shock',zone='hand');remove=self.add(s.engine,'Disenchant',zone='hand')
        private=self.add(s.engine,'Counterspell',seat='C',zone='hand',ref='counter-response-private')
        self.assert_closed(s,source);self.assert_closed(s,tap);self.prepare(s,mana={'C':3,'R':1,'W':1});self.checkpoint(s)
        self.cast_x(s,source,1,reserve={'C':1,'R':1,'W':1});self.assertIsNone(self.resolve(s));self.cast_for(s,'A',spell,['D'],reserve={'C':1,'W':1});self.priority(s,'A')
        action=next(a for a in s.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if a['id']=='activate:'+tap.ref+':ab2')
        result=s.act('pilot:A',{'action_id':action['id'],'targets':[source.ref],'pay':'auto'});self.assertTrue(result.ok,result.summary);self.resolve_top(s)
        self.assertEqual(3,s.state.cards[source.object_id].counters.get('charge'));self.cast_for(s,'A',remove,[source.ref]);self.resolve_top(s)
        self.assertEqual('graveyard',s.state.cards[source.object_id].zone);self.assertIsNone(self.resolve(s))
        self.assertEqual(40,s.state.players['D'].life);self.assertEqual('graveyard',s.state.cards[spell.object_id].zone);self.finish(s,private)

    def test_actual_xx_spell_mana_value_is_twice_announced_x_on_the_stack(self):
        s=self.session(2023130);first=self.add(s.engine,'Chalice of the Void',zone='hand',ref='counter-first-chalice')
        second=self.add(s.engine,'Chalice of the Void',zone='hand',ref='counter-second-chalice')
        private=self.add(s.engine,'Counterspell',seat='C',zone='hand',ref='counter-xx-private')
        self.prepare(s,mana={'C':6});self.checkpoint(s);self.cast_x(s,first,2,reserve={'C':2});self.assertIsNone(self.resolve(s))
        self.assertEqual(2,s.state.cards[first.object_id].counters.get('charge'));self.cast_x(s,second,1);self.assertIsNone(self.resolve(s))
        self.assertEqual('graveyard',s.state.cards[second.object_id].zone);self.assertEqual(0,sum(s.state.players['A'].mana_pool.values()));self.finish(s,private)

    def test_actual_matching_uncounterable_spell_triggers_but_still_resolves(self):
        s=self.session(2023140);source=self.add(s.engine,'Chalice of the Void',zone='hand');spell=self.add(s.engine,'Void Rend',seat='B',zone='hand')
        victim=self.add(s.engine,'Grizzly Bears');private=self.add(s.engine,'Counterspell',seat='C',zone='hand',ref='counter-uncounterable-private')
        s.state.players['B'].mana_pool.update({'W':1,'U':1,'B':1});self.prepare(s,mana={'C':6});self.checkpoint(s)
        self.cast_x(s,source,3);self.assertIsNone(self.resolve(s));self.cast_for(s,'B',spell,[victim.ref])
        self.assertTrue(any(i.kind=='triggered_ability' and i.source_object_id==source.object_id for i in s.state.stack))
        self.assertIsNone(self.resolve(s));self.assertEqual('graveyard',s.state.cards[victim.object_id].zone);self.finish(s,private)

    def test_actual_spell_copy_is_not_another_cast_or_counter_trigger(self):
        s=self.session(2023150);source=self.add(s.engine,'Chalice of the Void',zone='hand');copier=self.add(s.engine,'Lithoform Engine')
        spell=self.add(s.engine,'Shock',zone='hand');private=self.add(s.engine,'Counterspell',seat='C',zone='hand',ref='counter-copy-private')
        self.assert_closed(s,copier);self.prepare(s,mana={'C':5,'R':1});self.checkpoint(s)
        self.cast_x(s,source,1,reserve={'C':3,'R':1});self.assertIsNone(self.resolve(s));self.cast_for(s,'A',spell,['D'],reserve={'C':3})
        original=next(i.ref for i in s.state.stack if i.kind=='spell' and i.card_object_id==spell.object_id)
        self.priority(s,'A');action=next(a for a in s.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if a['id']=='activate:'+copier.ref+':ab2')
        result=s.act('pilot:A',{'action_id':action['id'],'targets':[original],'pay':'auto'});self.assertTrue(result.ok,result.summary)
        self.assertEqual('semantic.choice',self.resolve(s).kind);self.assertTrue(s.act('pilot:A',{'action_id':'choose','targets':['B']}).ok)
        self.assertEqual(1,sum(i.kind=='triggered_ability' and i.source_object_id==source.object_id for i in s.state.stack))
        self.assertIsNone(self.resolve(s));self.assertEqual(38,s.state.players['B'].life);self.assertEqual(40,s.state.players['D'].life)
        self.assertEqual(2,len(s.engine._current_turn_history('spell_cast')));self.finish(s,private)

    def test_fresh_unconditional_comparison_mutant_is_killed_by_native_nonmatch(self):
        from unittest.mock import patch
        with patch.object(SourceCounterCastValueSpec,'matches',return_value=True),self.assertRaises(AssertionError):
            self.test_actual_chalice_counters_any_caster_and_ignores_nonmatching_spell()


class CastThresholdCounterNativeTests(InheritedNativeFixture, unittest.TestCase):
    OBSERVER = 'Waveglass Collector'
    BLUE = 'Window on the Channel'
    WHITE = 'Quiet Market'
    ADD = 'Augment the Sill'
    BOUNCE = 'Back to the Levee'
    BORROW = 'Borrowed Watch'
    TEXT = ('Whenever you cast a blue spell, if this creature has fewer than two +1/+1 counters on it, '
            'put a +1/+1 counter on it.')

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / 'tests/fixtures/bound-effect-program-cards.json').read_bytes())

        def row(index, name, type_line, text, *, blue=False, flash=False):
            color = 'U' if blue else 'W'
            return {**base['cards'][0], 'oracle_id': f'00000000-0000-4000-8000-{994207 + index:012d}',
                    'name': name, 'type_line': type_line, 'oracle_text': text, 'mana_cost':'{' + color + '}',
                    'cmc': 1, 'colors': [color], 'color_identity': [color], 'power': '2' if flash else None,
                    'toughness': '3' if flash else None, 'keywords': ['Flash'] if flash else []}

        additions = [row(0, cls.OBSERVER, 'Creature — Scout', 'Flash\n' + cls.TEXT, flash=True),
                     row(1, cls.BLUE, 'Instant', 'You gain 1 life.', blue=True),
                     row(2, cls.WHITE, 'Instant', 'You gain 1 life.'),
                     row(3, cls.ADD, 'Instant', 'Put a +1/+1 counter on target creature.'),
                     row(4, cls.BOUNCE, 'Instant', "Return target creature to its owner's hand."),
                     row(5, cls.BORROW, 'Instant', 'Gain control of target creature until end of turn.')]
        fixture = folder / 'original-threshold-cast.json'
        fixture.write_text(json.dumps({**base, 'cards': [*base['cards'][:2], *additions], 'rulings': []}), encoding='utf-8')
        path = folder / 'original-threshold-cast.sqlite3'
        build_fixture_database([fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = 'Generic Bound Commander'
        cls.deck = DeckDefinition('Source-owned colored cast counter threshold',
                                  [DeckEntry(commander, 1, 'commander'), DeckEntry('Generic Bound Plains', 30)],
                                  [commander])

    def test_threshold_compiler_rejects_other_subject_and_withdrawn_authority(self):
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.source_counter_cast_value import SOURCE_THRESHOLD_CAST_CAPABILITY, SOURCE_THRESHOLD_CAST_FIELD

        row = self.db.lookup(self.OBSERVER, fuzzy=False)
        options = {'capability_registry':self.registry,'capability_profile':'commander_review'}
        exact = compile_oracle_card(row, **options)
        self.assertEqual('exact', exact.status, exact.material_residuals)
        node, = [node for node in exact.faces[0].nodes if node.event == 'spell.cast']
        self.assertIn(SOURCE_THRESHOLD_CAST_CAPABILITY, node.capability_dependencies)
        self.assertEqual({'schema_version': 1, 'color': 'U', 'bound': 2}, node.event_condition[SOURCE_THRESHOLD_CAST_FIELD])
        for text in (self.TEXT.replace('this creature has', 'target creature has'),
                     self.TEXT.replace('on it.', 'on any creature.'), self.TEXT.replace('fewer than', 'at least'),
                     self.TEXT.replace('you cast a blue spell', 'an opponent casts a blue spell')):
            with self.subTest(text=text):
                result = compile_oracle_card(replace(row, oracle_text=text), **options)
                self.assertFalse(any(SOURCE_THRESHOLD_CAST_CAPABILITY in n.capability_dependencies
                                     for face in result.faces for n in face.nodes))
        raw = read_capability_registry_document(ROOT / 'quorune/rules/capability-registry.json')
        raw['capabilities'] = [info for info in raw['capabilities'] if info['id'] != SOURCE_THRESHOLD_CAST_CAPABILITY]
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        result = compile_oracle_card(row, **(options | {'capability_registry':withheld}))
        self.assertNotEqual('exact', result.status)
        self.assertIn('capability:missing:' + SOURCE_THRESHOLD_CAST_CAPABILITY,
                      {reason for item in result.material_residuals for reason in item.blockers})

    def _threshold_run(self, case, *, replay=True):
        game = self.session(934207)
        observer = self.add(game.engine, self.OBSERVER, ref='threshold-original-source')
        observer.counters['+1/+1'] = 2 if case == 'initial-limit' else 1
        origin = observer.logical_object_id
        own_blue = self.add(game.engine, self.BLUE, zone='hand', ref='threshold-own-color')
        own_white = self.add(game.engine, self.WHITE, zone='hand', ref='threshold-wrong-color')
        foreign_blue = self.add(game.engine, self.BLUE, seat='B', zone='hand', ref='threshold-wrong-actor')
        response = self.add(game.engine, self.ADD, zone='hand', ref='threshold-response-add')
        bounce = self.add(game.engine, self.BOUNCE, seat='B', zone='hand')
        borrow = self.add(game.engine, self.BORROW, seat='B', zone='hand')
        for card in (observer, own_blue, own_white, foreign_blue, response, bounce, borrow):
            self.assert_closed(game, card)
        self.prepare(game, mana={'U': 2, 'W': 3})
        game.state.players['B'].mana_pool.update({'U': 2, 'W': 3})
        self.checkpoint(game)
        seat, spell = ('A', own_white) if case == 'wrong-color' else ('B', foreign_blue) if case == 'wrong-controller' else ('A', own_blue)
        self.cast(game, seat, spell)
        triggers = case not in {'initial-limit', 'wrong-color', 'wrong-controller'}
        self.assertEqual(int(triggers), self.trigger_count(game, observer))
        if triggers:
            self.assertEqual(origin, game.state.stack[-1].context['source_logical_object_id'])
        if case == 'response-limit':
            self.cast(game, 'A', response, [observer.ref])
            self.resolve_top(game)
        if case == 'changed-control':
            self.cast(game, 'B', borrow, [observer.ref])
            self.resolve_top(game)
            self.assertEqual('B', game.state.cards[observer.object_id].controller)
        if case == 'reentered':
            self.cast(game, 'B', bounce, [observer.ref])
            self.resolve_top(game)
            returned = game.state.cards[observer.object_id]
            self.assertEqual('hand', returned.zone)
            self.cast(game, 'A', returned)
            self.resolve_top(game)
            self.assertNotEqual(origin, game.state.cards[observer.object_id].logical_object_id)
        if replay:
            game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        expected = 0 if case == 'reentered' else 1 if case in {'wrong-color','wrong-controller'} else 2
        self.assertEqual(expected, game.state.cards[observer.object_id].counters.get('+1/+1', 0),
                         'the resolution must recheck the original source threshold')
        if replay:
            self.replay(game, load=True)

    def test_current_count_spell_actor_and_exact_incarnation_recheck_on_replay(self):
        cases = ('ordinary', 'initial-limit', 'response-limit', 'wrong-color', 'wrong-controller', 'changed-control', 'reentered')
        for case in cases:
            with self.subTest(case=case):
                self._threshold_run(case)

    def test_mutating_the_resolution_threshold_is_killed(self):
        from unittest.mock import patch
        from quorune.rules import source_counter_cast_value as source

        original = source.native_source_threshold_cast_matches

        def skip_recheck(condition, observer, occurrence):
            return 'source_threshold_cast_origin' in occurrence or original(condition, observer, occurrence)

        with patch.object(source, 'native_source_threshold_cast_matches', side_effect=skip_recheck):
            with self.assertRaisesRegex(AssertionError, 'resolution must recheck the original source threshold'):
                self._threshold_run('response-limit', replay=False)
