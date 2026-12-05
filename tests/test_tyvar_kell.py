"""Tyvar's Elf grant, loyalty sequence, and command-zone spell effect."""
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

TEXT=('Elves you control have "{T}: Add {B}."\n'
      '+1: Put a +1/+1 counter on up to one target Elf. Untap it. It gains deathtouch until end of turn.\n'
      '0: Create a 1/1 green Elf Warrior creature token.\n'
      '−6: You get an emblem with "Whenever you cast an Elf spell, it gains haste until end of turn and you draw two cards."')

class TyvarKellTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        cards.append({**base['cards'][0],'oracle_id':'14c8a590-88ec-4982-ad7b-36a219ff6de7','name':'Tyvar Kell',
            'type_line':'Legendary Planeswalker — Tyvar','mana_cost':'{2}{G}{G}','cmc':4,'oracle_text':TEXT,
            'power':None,'toughness':None,'loyalty':'3','colors':['G'],'color_identity':['G'],'keywords':[]})
        cards.append({**base['cards'][0],'oracle_id':'00000000-0000-4000-8000-000000925243','name':'Elf Witness',
            'type_line':'Creature — Elf Warrior','mana_cost':'{G}','cmc':1,'oracle_text':'','power':'2','toughness':'2',
            'colors':['G'],'color_identity':['G'],'keywords':[]})
        fixture=folder/'tyvar.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        db=folder/'tyvar.sqlite3';build_fixture_database([fixture],db);cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Tyvar Kell',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def activate(self,game,source,delta,targets=()):
        self.priority(game,'A');ability,=[a for a in game.engine._activated_abilities(game.state.cards[source.object_id]) if a.loyalty_delta==delta]
        result=game.act('pilot:A',{'action_id':f'activate:{source.ref}:{ability.ability_id}','targets':list(targets),'pay':'auto'})
        self.assertTrue(result.ok,result.summary)

    def test_original_child_programs_and_mutations(self):
        record=self.db.lookup('Tyvar Kell',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.rules.tyvar_elf_loyalty.native_tyvar_elf_plus',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)
        with patch('quorune.compiler.tyvar_elf_emblem.native_tyvar_elf_emblem',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_plus_one_uses_any_elf_and_preserves_optional_zero_target(self):
        for choose in (False,True):
            with self.subTest(choose=choose):
                game=self.session(925243+choose);source=self.add(game.engine,'Tyvar Kell');source.counters['loyalty']=3
                elf=self.add(game.engine,'Elf Witness',seat='B');elf.tapped=True
                hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='tyvar-private')
                self.assert_closed(game,source);self.prepare(game);self.checkpoint(game)
                self.activate(game,source,1,[elf.ref] if choose else []);game=self.replay(game,load=True)
                self.assertIsNone(self.resolve(game));current=game.state.cards[elf.object_id]
                self.assertEqual(1 if choose else 0,current.counters.get('+1/+1',0));self.assertEqual(not choose,current.tapped)
                self.assertEqual(choose,'deathtouch' in game.engine._combat_keywords(current))
                for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
                    self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
                self.replay(game,load=True)

    def test_emblem_cast_elf_gets_haste_and_two_draws_with_replay(self):
        game=self.session(925245);source=self.add(game.engine,'Tyvar Kell');source.counters['loyalty']=6
        elf=self.add(game.engine,'Elf Witness',zone='hand');self.assert_closed(game,source);self.prepare(game,mana={'G':1});self.checkpoint(game)
        self.activate(game,source,-6);self.assertIsNone(self.resolve(game));self.priority(game,'A')
        hand=len(game.state.players['A'].zones['hand']);self.cast(game,'A',elf);self.resolve_top(game)
        self.assertEqual(hand-1+2,len(game.state.players['A'].zones['hand']))
        game=self.replay(game,load=True);self.assertIsNone(self.resolve(game))
        self.assertEqual('battlefield',game.state.cards[elf.object_id].zone)
        self.assertIn('haste',game.engine._combat_keywords(game.state.cards[elf.object_id]))
        self.replay(game,load=True)
