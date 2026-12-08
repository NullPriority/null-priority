"""Distinct monocolor search, opponent exclusion and terminal exile."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database

TEXT=('Search your library for up to three monocolored cards with different names and exile them. '
      'An opponent chooses one of those cards. Shuffle that card into your library. '
      'You may cast the other cards without paying their mana costs. Exile Emergent Ultimatum.')

class UltimatumSearchTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        def row(i,name,colors,cost='{1}',text='You gain 1 life.'):
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{922900+i:012d}',
                'name':name,'type_line':'Sorcery','mana_cost':cost,'cmc':1,'oracle_text':text,'power':None,
                'toughness':None,'colors':colors,'color_identity':colors,'keywords':[]}
        source=row(0,'Emergent Ultimatum',['B','G','U'],'{B}{B}{G}{G}{G}{U}{U}',TEXT)
        source.update(oracle_id='0eecdfb3-3b05-4051-a660-060ff6df80ef',cmc=7)
        cards.extend((source,row(1,'Ultimatum Red',['R']),row(2,'Ultimatum Green',['G']),
                      row(3,'Ultimatum Blue',['U']),row(4,'Ultimatum Multicolor',['U','R'])))
        fixture=folder/'ultimatum.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        database=folder/'ultimatum.sqlite3';build_fixture_database([fixture],database)
        cls.db=CardDatabase(database);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Ultimatum search',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_original_source_has_terminal_exile_and_exact_native_grammar(self):
        source=self.db.lookup('Emergent Ultimatum',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(source,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.rules.ultimatum_search.native_ultimatum_search_body',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(source,**opts).status)

    def test_private_search_public_opponent_choice_and_one_cast(self):
        game=self.session(922901);source=self.add(game.engine,'Emergent Ultimatum',zone='hand')
        red=self.add(game.engine,'Ultimatum Red',zone='library',ref='ult-red')
        duplicate=self.add(game.engine,'Ultimatum Red',zone='library',ref='ult-red-duplicate')
        green=self.add(game.engine,'Ultimatum Green',zone='library',ref='ult-green')
        blue=self.add(game.engine,'Ultimatum Blue',zone='library',ref='ult-blue')
        multi=self.add(game.engine,'Ultimatum Multicolor',zone='library',ref='ult-multi')
        self.assert_closed(game,source);self.prepare(game,mana={'B':2,'G':3,'U':2});self.checkpoint(game);self.cast(game,'A',source)
        self.assertEqual('semantic.choice',self.resolve(game).kind)
        packet=game.packet('pilot:A',full=True)['decision']['ctx'];eligible=packet['legal_actions'][0]['choice_schema']['legal_refs']
        self.assertIn(red.ref,eligible);self.assertNotIn(multi.ref,eligible)
        for principal in ('pilot:B','pilot:C','pilot:D','spectator'):
            projected=json.dumps(game.packet(principal,full=True));self.assertNotIn(red.ref,projected);self.assertNotIn(green.ref,projected)
        before=authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:A',{'action_id':'choose','cards':[red.ref,duplicate.ref]}).ok)
        self.assertEqual(before,authoritative_state_hash(game.state));game=self.replay(game,load=True)
        chosen=game.act('pilot:A',{'action_id':'choose','cards':[red.ref,green.ref,blue.ref]});self.assertTrue(chosen.ok,chosen.summary)
        self.assertEqual('semantic.choice',game.state.pending_decision.kind)
        choice=game.act('pilot:A',{'action_id':'choose','opponent':'B'});self.assertTrue(choice.ok,choice.summary)
        self.assertEqual(['B'],game.state.pending_decision.actors)
        game=self.replay(game,load=True);choice=game.act('pilot:B',{'action_id':'choose','cards':[red.ref]});self.assertTrue(choice.ok,choice.summary)
        self.assertEqual('library',game.state.cards[red.object_id].zone)
        ctx=game.packet('pilot:A',full=True)['decision']['ctx'];option=next(o for o in ctx['cast_options'] if o['card']==green.ref)
        choice=game.act('pilot:A',{'action_id':'choose','choice':'cast','cast':{'cost_option':option['id']}})
        self.assertTrue(choice.ok,choice.summary)
        if game.state.pending_decision.kind=='semantic.choice':
            choice=game.act('pilot:A',{'action_id':'choose','choice':'decline'});self.assertTrue(choice.ok,choice.summary)
        self.assertIsNone(self.resolve(game));self.assertEqual('graveyard',game.state.cards[green.object_id].zone)
        self.assertEqual('exile',game.state.cards[blue.object_id].zone);self.assertEqual('exile',game.state.cards[source.object_id].zone)
        self.replay(game,load=True)

    def test_find_nothing_still_shuffles_and_exiles_resolving_spell(self):
        game=self.session(922902);source=self.add(game.engine,'Emergent Ultimatum',zone='hand')
        self.assert_closed(game,source);self.prepare(game,mana={'B':2,'G':3,'U':2});self.checkpoint(game)
        self.cast(game,'A',source);decision=self.resolve(game)
        if decision is not None and decision.kind=='semantic.choice':
            result=game.act('pilot:A',{'action_id':'choose','cards':[]});self.assertTrue(result.ok,result.summary)
        self.assertIsNone(self.resolve(game));self.assertEqual('exile',game.state.cards[source.object_id].zone)
        self.replay(game,load=True)

class UltimatumSearchScopeTests(unittest.TestCase):
    def test_native_color_and_shared_face_name_rejections(self):
        from _quorune_rules_native import native_distinct_monocolored_candidates as valid
        self.assertTrue(valid([(['U'],['first','second']),(['G'],['third'])]))
        self.assertFalse(valid([(['U'],['first','second']),(['G'],['second'])]))
        self.assertFalse(valid([(['U','G'],['first'])]));self.assertTrue(valid([]))
