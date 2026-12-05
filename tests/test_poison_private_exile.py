"""Original poison-qualified face-down top exile and private play witnesses."""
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
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database

TEXT = ('Flying, vigilance, toxic 2\nCorrupted — At the beginning of your end step, each opponent who has three or more '
        'poison counters exiles the top card of their library face down. You may look at and play those cards '
        'for as long as they remain exiled, and you may spend mana as though it were mana of any color to cast those spells.')

class PoisonPrivateExileTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory(); folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[row for row in base['cards'] if row['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        source={**base['cards'][0], 'oracle_id':'9fb7982f-fe35-4dea-a515-a0039ddbbaec', 'name':'Ixhel, Scion of Atraxa',
            'type_line':'Legendary Creature — Phyrexian Angel','mana_cost':'{1}{W}{B}{G}','cmc':4,'oracle_text':TEXT,
            'power':'2','toughness':'5','colors':['B','G','W'],'color_identity':['B','G','W'],
            'keywords':['Flying','Vigilance','Toxic','Corrupted']}
        bolt={**base['cards'][0], 'oracle_id':'00000000-0000-4000-8000-009208019999', 'name':'Poison Exile Bolt',
            'type_line':'Instant','mana_cost':'{R}','cmc':1,'oracle_text':'Poison Exile Bolt deals 1 damage to any target.',
            'power':None,'toughness':None,'colors':['R'],'color_identity':['R'],'keywords':[]}
        cards.extend((source,bolt))
        fixture=folder/'poison-private-exile.json'; fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        database=folder/'poison-private-exile.sqlite3'; build_fixture_database([fixture],database)
        cls.db=CardDatabase(database);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Poison private exile',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_original_scope_and_native_condition_mutation(self):
        source=self.db.lookup('Ixhel, Scion of Atraxa',fuzzy=False)
        options={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(source,**options);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.compiler.poison_private_exile.native_poison_private_exile_body',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(source,**options).status)
        for old,new in (('three or more','two or more'),('face down','face up'),('your end step','each end step')):
            self.assertNotEqual('exact',compile_oracle_card(replace(source,oracle_text=TEXT.replace(old,new)),**options).status)

    def test_per_opponent_threshold_private_incarnations_and_replay(self):
        from quorune.rules.private_opponent_top_exile import FIELD, current_private_top_exile_permission
        game=self.session(920801);source=self.add(game.engine,'Ixhel, Scion of Atraxa')
        white_land=self.add(game.engine,'Generic Bound Plains',ref='private-exile-white-mana')
        tops=[]
        for seat in 'BCD':
            card=self.add(game.engine,'Poison Exile Bolt' if seat=='D' else 'Generic Bound Body',seat=seat,zone='library',ref='private-poison-'+seat)
            card.known_to=[];card.revealed_to=[];tops.append(card)
        self.assert_closed(game,source);self.assert_closed(game,tops[2]);self.prepare(game)
        for seat,value in zip('BCD',(3,2,4)):game.state.players[seat].poison=value
        self.checkpoint(game)
        self.until(game,lambda s:s.state.step=='end_step' and any(i.source_object_id==source.object_id for i in s.state.stack))
        self.assertIsNone(self.resolve(game))
        for card,qualifies in zip(tops,(True,False,True)):
            current=game.state.cards[card.object_id]
            self.assertEqual('exile' if qualifies else 'library',current.zone)
            if not qualifies:continue
            self.assertTrue(current.face_down);self.assertEqual(['A'],current.known_to)
            permission=current_private_top_exile_permission(game.state,'A',current)
            self.assertTrue(permission['allow_any_mana_type'])
            self.assertEqual(current.logical_object_id,current.annotations[FIELD]['identity'])
            for seat in 'BCD':
                self.assertIsNone(current_private_top_exile_permission(game.state,seat,current))
                self.assertNotIn(current.printed_name,json.dumps(game.packet('pilot:'+seat,full=True)))
        self.priority(game,'A')
        rows=game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        mana=next(row for row in rows if row['id'].startswith('activate:'+white_land.ref+':'))
        tapped=game.act('pilot:A',{'action_id':mana['id'],'pay':'auto'})
        self.assertTrue(tapped.ok,tapped.summary)
        self.cast(game,'A',tops[2],['B'])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(39,game.state.players['B'].life)
        self.assertEqual('graveyard',game.state.cards[tops[2].object_id].zone)
        self.replay(game,load=True)

class PoisonPrivateExileNativeTests(unittest.TestCase):
    def test_each_opponent_independently_meets_exact_three_threshold(self):
        from _quorune_rules_native import native_poison_private_exile_owners
        self.assertEqual(['B','D'],native_poison_private_exile_owners('A',[('A',9),('B',3),('C',2),('D',4)]))
        self.assertEqual([],native_poison_private_exile_owners('A',[('A',3),('B',2)]))
        with self.assertRaises(ValueError):native_poison_private_exile_owners('A',[('A',0),('B',-1)])
        with self.assertRaises(ValueError):native_poison_private_exile_owners('A',[('A',0),('B',3),('B',3)])

    def test_independent_runtime_frame_rejects_malformed_source_and_event(self):
        from types import SimpleNamespace
        from quorune.rules.poison_private_exile import CAPABILITY, MECHANIC, effect, runtime_dependencies
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from quorune.rules.cumulative_object_upkeep import CONTROLLER_UPKEEP

        # Use the existing schedule's ungated controller/step branch.
        schedule={'all':[{'field':'player','op':'eq','value':'$source.controller'},
                         {'field':'step','op':'eq','value':'end_step'}]}
        program=SimpleNamespace(effects=(effect(),),target_schema=None,coverage=(MECHANIC,CURRENT_ABILITY_FRAGMENT_COVERAGE),
            event='step.begin',active_zone='battlefield',event_condition=schedule,cost_schema=None,handlers=(),
            trigger_limit=None,ability_id='trigger:poison',capability_dependencies=(CAPABILITY,))
        self.assertIn(CAPABILITY,runtime_dependencies(program))
        with self.assertRaises(ValueError):
            runtime_dependencies(SimpleNamespace(**{**vars(program),'event':'creature.attacks'}))
        with self.assertRaises(ValueError):
            runtime_dependencies(SimpleNamespace(**{**vars(program),'event_condition':CONTROLLER_UPKEEP}))
