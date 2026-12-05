"""Actual B/R mana decides only who makes the nonland keeper choices."""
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

TEXT=('Each player chooses an artifact, a creature, an enchantment, and a planeswalker from among the nonland '
      'permanents they control, then sacrifices the rest. If {B}{R} was spent to cast this spell, '
      'you choose the permanents for each player instead.')

class MythosKeepTypesTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        def row(i,name,kind,text='',cost='{1}',cmc=1,power=None,toughness=None):
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{922200+i:012d}',
                'name':name,'type_line':kind,'mana_cost':cost,'cmc':cmc,'oracle_text':text,'power':power,
                'toughness':toughness,'colors':[],'color_identity':[],'keywords':[]}
        source=row(0,'Mythos of Snapdax','Sorcery',TEXT,'{2}{W}{W}',4)
        source.update(oracle_id='4b0b4d16-1d2b-497e-a1ae-bfb89eece665',colors=['W'],color_identity=['W'])
        cards.extend((source,row(1,'Keeper Artifact Creature','Artifact Creature — Construct',power='1',toughness='1'),
            row(2,'Keeper Artifact Land','Artifact Land'),row(3,'Keeper Extra Creature','Creature — Bear',power='2',toughness='2')))
        fixture=folder/'mythos.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        database=folder/'mythos.sqlite3';build_fixture_database([fixture],database)
        cls.db=CardDatabase(database);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Mythos type choices',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_original_complete_source_and_native_paid_color_gate(self):
        source=self.db.lookup('Mythos of Snapdax',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(source,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.compiler.mythos_keep_types.native_mythos_keep_paid_colors',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(source,**opts).status)

    def test_real_spell_uses_affected_player_or_caster_for_nonland_choices(self):
        for paid in (False,True):
            with self.subTest(paid=paid):
                game=self.session(922201+paid);spell=self.add(game.engine,'Mythos of Snapdax',zone='hand')
                own=self.add(game.engine,'Generic Bound Body');multi=self.add(game.engine,'Keeper Artifact Creature',seat='B')
                land=self.add(game.engine,'Keeper Artifact Land',seat='B');extra=self.add(game.engine,'Keeper Extra Creature',seat='B')
                hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='mythos-private')
                self.assert_closed(game,spell);mana={'W':2,**({'B':1,'R':1} if paid else {'C':2})}
                self.prepare(game,mana=mana);self.checkpoint(game);self.cast(game,'A',spell)
                for affected,category,ref in (('A','creature',own.ref),('B','artifact',multi.ref),('B','creature',multi.ref)):
                    decision=self.resolve(game);chooser='A' if paid else affected
                    self.assertEqual(('semantic.choice',[chooser]),(decision.kind,decision.actors))
                    ctx=game.packet('pilot:'+chooser,full=True)['decision']['ctx'];self.assertEqual((affected,category),(ctx['affected'],ctx['category']))
                    options=ctx['legal_actions'][0]['choice_schema']['legal_refs']
                    if affected=='B' and category=='artifact':self.assertNotIn(land.ref,options)
                    before=authoritative_state_hash(game.state);other='B' if chooser=='A' else 'A'
                    self.assertFalse(game.act('pilot:'+other,{'action_id':'choose','cards':[ref]}).ok)
                    self.assertEqual(before,authoritative_state_hash(game.state));game=self.replay(game,load=True)
                    result=game.act('pilot:'+chooser,{'action_id':'choose','cards':[ref]});self.assertTrue(result.ok,result.summary)
                self.assertIsNone(self.resolve(game));self.assertEqual('graveyard',game.state.cards[extra.object_id].zone)
                self.assertEqual('battlefield',game.state.cards[land.object_id].zone)
                self.assertEqual('battlefield',game.state.cards[multi.object_id].zone)
                for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
                    self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
                self.replay(game,load=True)

class MythosKeepTypesScopeTests(unittest.TestCase):
    def test_native_paid_color_condition_is_conjunctive(self):
        from _quorune_rules_native import native_mythos_controller_chooses as chooses
        self.assertTrue(chooses(1,1));self.assertFalse(chooses(0,1));self.assertFalse(chooses(1,0));self.assertFalse(chooses(0,0))
