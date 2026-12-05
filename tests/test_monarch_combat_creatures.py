"""A monarch's simultaneous combat damage sources are tapped and stunned once."""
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

TEXT=("Flying, double strike, haste\nWhen Tamiyo enters, you become the monarch.\n"
      "Whenever one or more creatures deal combat damage to you while you're the monarch, tap those creatures and put a stun counter on each of them.")

class MonarchCombatCreaturesTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        def row(i,name,kind,text='',power=None,toughness=None):
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{923400+i:012d}',
                'name':name,'type_line':kind,'mana_cost':'{1}','cmc':1,'oracle_text':text,'power':power,
                'toughness':toughness,'colors':[],'color_identity':[],'keywords':[]}
        source=row(0,'Tamiyo, Upriser Crowned','Legendary Creature — Moonfolk Warrior',TEXT,'3','5')
        source.update(oracle_id='8e0f2e26-1e14-422a-aafe-e1da38ab10a3',mana_cost='{4}{R}{W}',cmc=6,colors=['R','W'],color_identity=['R','W'],keywords=['Flying','Haste','Double strike'])
        attacker=row(1,'Vigilant Damage Creature','Creature — Soldier','Vigilance','2','2');attacker.update(keywords=['Vigilance'])
        cards.extend((source,attacker));fixture=folder/'monarch-damage.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        database=folder/'monarch-damage.sqlite3';build_fixture_database([fixture],database)
        cls.db=CardDatabase(database);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Monarch grouped damage',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_original_source_and_native_group_grammar(self):
        record=self.db.lookup('Tamiyo, Upriser Crowned',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.compiler.monarch_combat_creatures.native_monarch_combat_creatures_trigger',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_simultaneous_damage_batches_one_trigger_and_taps_both_originals(self):
        game=self.session(923401);source=self.add(game.engine,'Tamiyo, Upriser Crowned')
        first=self.add(game.engine,'Vigilant Damage Creature',seat='B',ref='monarch-attacker-one')
        second=self.add(game.engine,'Vigilant Damage Creature',seat='B',ref='monarch-attacker-two')
        for card in (first,second):card.acquired_control_turn_count=-1
        hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='monarch-private')
        self.assert_closed(game,source);self.prepare(game,active='B');game.state.monarch='A';self.checkpoint(game)
        self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='combat.attackers')
        result=game.act('pilot:B',{'action_id':'attack','attackers':{first.ref:'A',second.ref:'A'}});self.assertTrue(result.ok,result.summary)
        self.until(game,lambda s:any(i.source_object_id==source.object_id for i in s.state.stack))
        self.assertEqual(1,self.trigger_count(game,source));game=self.replay(game,load=True)
        self.assertIsNone(self.resolve(game))
        for card in (first,second):
            current=game.state.cards[card.object_id];self.assertTrue(current.tapped);self.assertEqual(1,current.counters['stun'])
        for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
            self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
        self.replay(game,load=True)

class MonarchCombatCreaturesScopeTests(unittest.TestCase):
    def test_native_positive_combat_player_creature_only(self):
        from _quorune_rules_native import native_monarch_combat_creature_indices as indices
        self.assertEqual([0],indices([(True,True,True,True,True),(False,True,True,True,True),
                                      (True,False,True,True,True),(True,True,False,True,True)]))
