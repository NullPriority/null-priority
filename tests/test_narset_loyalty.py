"""Narset loyalty mana, optional discard reflexive, and command emblem."""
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

TEXT=('+1: You gain 2 life. Add {U}, {R}, or {W}. Spend this mana only to cast a noncreature spell.\n'
      '−2: Draw a card, then you may discard a card. When you discard a nonland card this way, '
      "Narset deals damage equal to that card's mana value to target creature or planeswalker.\n"
      '−6: You get an emblem with "Whenever you cast a noncreature spell, this emblem deals 2 damage to any target."')

class NarsetLoyaltyTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        def row(i,name,kind,cost,cmc,text='',power=None,toughness=None):
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{922300+i:012d}',
                'name':name,'type_line':kind,'mana_cost':cost,'cmc':cmc,'oracle_text':text,'power':power,
                'toughness':toughness,'colors':[],'color_identity':[],'keywords':[]}
        source=row(0,'Narset of the Ancient Way','Legendary Planeswalker — Narset','{1}{U}{R}{W}',4,TEXT)
        source.update(oracle_id='b7ac6e89-941f-4ad9-a437-38ec38ec5263',colors=['U','R','W'],color_identity=['U','R','W'],loyalty='4')
        cards.extend((source,row(1,'Narset Discard Three','Instant','{3}',3,'You gain 1 life.'),
            row(2,'Narset Damage Witness','Creature — Giant','{1}',1,power='1',toughness='5'),
            row(3,'Narset Mana Spell','Instant','{U}',1,'You gain 1 life.'),
            row(4,'Narset Mana Creature','Creature — Bird','{U}',1,power='1',toughness='1')))
        fixture=folder/'narset.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        database=folder/'narset.sqlite3';build_fixture_database([fixture],database)
        cls.db=CardDatabase(database);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Narset loyalty',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def activate(self,game,source,delta):
        self.priority(game,'A');current=game.state.cards[source.object_id]
        ability,=tuple(a for a in game.engine._activated_abilities(current) if a.loyalty_delta==delta)
        actions=game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        offer,=tuple(row for row in actions if row.get('source')==source.ref and row.get('ability')==ability.ability_id)
        result=game.act('pilot:A',{'action_id':offer['id'],'pay':'auto'});self.assertTrue(result.ok,result.summary)

    def test_original_loyalty_and_emblem_close(self):
        record=self.db.lookup('Narset of the Ancient Way',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.rules.narset_loyalty_mana.native_narset_plus',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)
        with patch('quorune.rules.narset_discard_reflexive.native_narset_minus',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_plus_one_chooses_restricted_mana_and_rejects_creature_spell(self):
        from quorune.mana_provenance import restricted_mana
        from quorune.rules.narset_loyalty_mana import RESTRICTION
        game=self.session(922301);source=self.add(game.engine,'Narset of the Ancient Way');source.counters['loyalty']=4
        allowed=self.add(game.engine,'Narset Mana Spell',zone='hand');forbidden=self.add(game.engine,'Narset Mana Creature',zone='hand')
        self.assert_closed(game,source);self.prepare(game);self.checkpoint(game);life=game.state.players['A'].life
        self.activate(game,source,1);self.assertEqual('semantic.choice',self.resolve(game).kind)
        game=self.replay(game,load=True);result=game.act('pilot:A',{'action_id':'choose','choice':'U'});self.assertTrue(result.ok,result.summary)
        self.assertIsNone(self.resolve(game));self.assertEqual(life+2,game.state.players['A'].life)
        self.assertEqual(1,restricted_mana(game.state.players['A'])[RESTRICTION]['U'])
        self.priority(game,'A');before=authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:A',{'action_id':'cast:'+forbidden.ref,'pay':'auto'}).ok)
        self.assertEqual(before,authoritative_state_hash(game.state));self.cast(game,'A',allowed);self.assertIsNone(self.resolve(game));self.replay(game,load=True)

    def test_minus_two_land_and_nonland_discard_create_different_reflexive_outcomes(self):
        for nonland in (False,True):
            with self.subTest(nonland=nonland):
                game=self.session(922302+nonland);source=self.add(game.engine,'Narset of the Ancient Way');source.counters['loyalty']=4
                selected=self.add(game.engine,'Narset Discard Three' if nonland else 'Generic Bound Plains',zone='hand',ref='narset-discard')
                victim=self.add(game.engine,'Narset Damage Witness',seat='B')
                hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='narset-private')
                self.assert_closed(game,source)
                self.prepare(game);self.checkpoint(game);self.activate(game,source,-2)
                self.assertEqual('semantic.choice',self.resolve(game).kind);before=authoritative_state_hash(game.state)
                self.assertFalse(game.act('pilot:B',{'action_id':'choose','cards':[selected.ref]}).ok)
                self.assertEqual(before,authoritative_state_hash(game.state));game=self.replay(game,load=True)
                result=game.act('pilot:A',{'action_id':'choose','cards':[selected.ref]});self.assertTrue(result.ok,result.summary)
                self.assertEqual('graveyard',game.state.cards[selected.object_id].zone)
                if nonland:
                    self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.target')
                    self.target(game,'A',[victim.ref]);self.assertIsNone(self.resolve(game))
                    self.assertEqual(3,game.state.cards[victim.object_id].marked_damage)
                else:self.assertIsNone(self.resolve(game));self.assertEqual(0,game.state.cards[victim.object_id].marked_damage)
                for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
                    self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
                self.replay(game,load=True)

    def test_minus_six_creates_command_emblem(self):
        game=self.session(922304);source=self.add(game.engine,'Narset of the Ancient Way');source.counters['loyalty']=6
        spell=self.add(game.engine,'Narset Mana Spell',zone='hand')
        self.assert_closed(game,source);self.assert_closed(game,spell);self.prepare(game,mana={'U':1});self.checkpoint(game);self.activate(game,source,-6)
        self.assertIsNone(self.resolve(game))
        emblems=[c for c in game.state.cards.values() if c.object_kind=='emblem' and c.controller=='A']
        self.assertEqual(1,len(emblems));self.assertEqual('command',emblems[0].zone)
        before=game.state.players['B'].life;self.cast(game,'A',spell)
        self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.target')
        self.target(game,'A',['B']);self.assertIsNone(self.resolve(game))
        self.assertEqual(before-2,game.state.players['B'].life);self.replay(game,load=True)

class NarsetLoyaltyScopeTests(unittest.TestCase):
    def test_native_nonland_damage_boundary(self):
        from _quorune_rules_native import native_narset_discard_damage as amount
        self.assertEqual(0,amount(True,0));self.assertEqual(3,amount(True,3));self.assertIsNone(amount(False,3));self.assertIsNone(amount(True,-1))
