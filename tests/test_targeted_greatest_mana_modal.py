"""Three modal branches and affected-player ranked sacrifice witnesses."""
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database

TEXT = ('Choose one —\n• Target opponent sacrifices a creature or planeswalker they control with the greatest mana value '
        'among creatures and planeswalkers they control.\n• Exile the top three cards of your library. Until your next end step, '
        'you may play those cards.\n• Exile target player\'s graveyard.')

class TargetedGreatestManaModalTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory(); folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[row for row in base['cards'] if row['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        def row(i,name,kind,cost,cmc,text='',power=None,toughness=None,loyalty=None):
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{921000+i:012d}', 'name':name,
                'type_line':kind,'mana_cost':cost,'cmc':cmc,'oracle_text':text,'power':power,'toughness':toughness,
                'loyalty':loyalty,'colors':[],'color_identity':[],'keywords':[]}
        source=row(0,'Riveteers Charm','Instant','{B}{R}{G}',3,TEXT)
        source.update(oracle_id='54e1b7f3-096a-4eb0-bcce-cce036d6cbe5',colors=['B','G','R'],color_identity=['B','G','R'])
        cards.extend((source,row(1,'Equal Ranked Creature','Creature — Bear','{3}',3,power='3',toughness='3'),
            row(2,'Equal Ranked Walker','Planeswalker — Jace','{3}',3,loyalty='4'),
            row(3,'Lower Ranked Creature','Creature — Bear','{1}',1,power='1',toughness='1')))
        fixture=folder/'target-greatest-mana-modal.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        database=folder/'target-greatest-mana-modal.sqlite3';build_fixture_database([fixture],database)
        cls.db=CardDatabase(database);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Three modal choices',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def _cast_mode(self,game,source,mode,targets):
        self.priority(game,'A');offer=self.action(game,'A',source)
        command={'action_id':offer['id'],'modes':[mode],'targets':targets,'pay':'auto'}
        before=authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:C',command).ok)
        self.assertEqual(before,authoritative_state_hash(game.state))
        result=game.act('pilot:A',command);self.assertTrue(result.ok,result.summary)
        self.assertEqual([mode],game.state.stack[-1].modes)

    def test_original_modal_and_native_ingress_mutation(self):
        source=self.db.lookup('Riveteers Charm',fuzzy=False)
        options={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(source,**options);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.rules.targeted_greatest_mana_sacrifice.native_targeted_greatest_mana_sacrifice_body',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(source,**options).status)
        self.assertNotEqual('exact',compile_oracle_card(replace(source,oracle_text=TEXT.replace('greatest mana value','least mana value')),**options).status)

    def test_mode_one_affected_opponent_chooses_a_greatest_tie(self):
        game=self.session(921001);source=self.add(game.engine,'Riveteers Charm',zone='hand')
        creature=self.add(game.engine,'Equal Ranked Creature',seat='B');walker=self.add(game.engine,'Equal Ranked Walker',seat='B')
        walker.counters['loyalty']=4
        lower=self.add(game.engine,'Lower Ranked Creature',seat='B');foreign=self.add(game.engine,'Equal Ranked Creature',seat='C',ref='foreign-ranked-creature')
        self.assert_closed(game,source);self.prepare(game,mana={'B':1,'R':1,'G':1});self.checkpoint(game)
        self._cast_mode(game,source,'mode_1',['B'])
        self.assertEqual('choice.apnap',self.resolve(game).kind)
        decision=game.state.pending_decision;self.assertEqual(['B'],decision.actors)
        self.assertEqual({creature.ref,walker.ref},set(decision.payload_by_actor['B']['options']))
        before=authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:B',{'action_id':'choose','cards':[lower.ref]}).ok)
        self.assertFalse(game.act('pilot:A',{'action_id':'choose','cards':[creature.ref]}).ok)
        self.assertEqual(before,authoritative_state_hash(game.state))
        game=self.replay(game,load=True)
        accepted=game.act('pilot:B',{'action_id':'choose','cards':[walker.ref]});self.assertTrue(accepted.ok,accepted.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual('graveyard',game.state.cards[walker.object_id].zone)
        self.assertEqual('battlefield',game.state.cards[creature.object_id].zone)
        self.assertEqual('battlefield',game.state.cards[foreign.object_id].zone)
        self.replay(game,load=True)

    def test_modes_two_and_three_are_independent_and_replay(self):
        for mode in ('mode_2','mode_3'):
            with self.subTest(mode=mode):
                game=self.session(921002+(mode=='mode_3'));source=self.add(game.engine,'Riveteers Charm',zone='hand')
                target=self.add(game.engine,'Generic Bound Body',seat='C',zone='graveyard',ref='mode-three-grave')
                other=self.add(game.engine,'Generic Bound Body',seat='B',zone='graveyard',ref='unselected-grave')
                self.assert_closed(game,source);self.prepare(game,mana={'B':1,'R':1,'G':1});self.checkpoint(game)
                self._cast_mode(game,source,mode,[] if mode=='mode_2' else ['C'])
                self.assertIsNone(self.resolve(game))
                self.assertEqual('exile' if mode=='mode_3' else 'graveyard',game.state.cards[target.object_id].zone)
                self.assertEqual('graveyard',game.state.cards[other.object_id].zone)
                if mode=='mode_2':self.assertEqual(3,len(game.state.players['A'].zones['exile']))
                self.replay(game,load=True)

class TargetedGreatestManaNativeTests(unittest.TestCase):
    def test_rank_then_remove_prohibited_ties_without_promoting_smaller(self):
        from _quorune_rules_native import native_greatest_mana_eligible
        self.assertEqual(['walker'],native_greatest_mana_eligible([('creature',3,True),('walker',3,False),('low',2,False)]))
        self.assertEqual([],native_greatest_mana_eligible([('creature',3,True),('low',2,False)]))
        with self.assertRaises(ValueError):native_greatest_mana_eligible([('invalid',-1,False)])

    def test_independent_modal_runtime_rejects_boolean_count_or_forged_branch(self):
        from types import SimpleNamespace
        from quorune.rules.targeted_greatest_mana_sacrifice import CAPABILITY, result_effect, runtime_dependencies, target_schema
        mode={**target_schema(),'effects':[result_effect()],'mechanics':['fixed-affected-player-sacrifice','sacrifice','cr-115-targets']}
        schema={'mode_count':1,'modes':{'mode_1':mode}}
        program=SimpleNamespace(event='resolve',active_zone='stack',ability_id='spell:modal',effects=(),handlers=(),
            target_schema=schema,cost_schema=None,event_condition=None,capability_dependencies=(CAPABILITY,))
        self.assertIn(CAPABILITY,runtime_dependencies(program))
        bad={'mode_count':True,'modes':{'mode_1':mode}}
        with self.assertRaises(ValueError):runtime_dependencies(SimpleNamespace(**{**vars(program),'target_schema':bad}))
        wrong={**mode,'effects':[{**result_effect(),'count':2}]}
        with self.assertRaises(ValueError):runtime_dependencies(SimpleNamespace(**{**vars(program),'target_schema':{'mode_count':1,'modes':{'mode_1':wrong}}}))
