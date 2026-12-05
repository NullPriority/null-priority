"""Companion setup, deck facts, once-only action, timing, and replay."""
import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.model import GameConfig
from quorune.oracle_ir import compile_oracle_card
from quorune.profiles import deck_list_fingerprint
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.session import CommanderSession
from scripts.build_test_database import build_fixture_database

TEXT=("Companion — Each permanent card in your starting deck has an activated ability. "
      "(If this card is your chosen companion, you may put it into your hand from outside the game for {3} as a sorcery.)\n"
      "Abilities you activate that aren't mana abilities cost {2} less to activate. "
      "This effect can't reduce the mana in that cost to less than one mana.\n"
      "{1}, {T}: Target creature can't block this turn.")

class ActivatedCompanionTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[row for row in base['cards'] if row['name'] in {'Generic Bound Plains','Generic Bound Body'}]
        def row(i,name,kind,cost,cmc,text='',power=None,toughness=None):
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{920200+i:012d}','name':name,
                'type_line':kind,'mana_cost':cost,'cmc':cmc,'oracle_text':text,'power':power,'toughness':toughness,
                'colors':['R','W'],'color_identity':['R','W'],'keywords':[]}
        source=row(0,'Zirda, the Dawnwaker','Legendary Creature — Elemental Fox','{1}{R/W}{R/W}',3,TEXT,'3','3')
        source.update(oracle_id='7b515c56-7b1e-42a8-82b0-1b30201fb162',keywords=['Companion'])
        commander=row(1,'Activated Role Commander','Legendary Creature — Human','{R}{W}',2,'{T}: Add {C}.','2','2')
        cards.extend((source,commander,row(2,'Companion Timing Probe','Instant','{W}',1,'You gain 1 life.')))
        fixture=folder/'activated-companion.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        database=folder/'activated-companion.sqlite3';build_fixture_database([fixture],database)
        cls.db=CardDatabase(database);cls.registry=load_default_capability_registry()

    @staticmethod
    def deck(*,role=None,invalid=False):
        rows=[DeckEntry('Activated Role Commander',1,'commander'),DeckEntry('Generic Bound Plains',98 if invalid else 99)]
        if invalid:rows.append(DeckEntry('Generic Bound Body',1))
        if role:rows.append(DeckEntry('Zirda, the Dawnwaker',1,role))
        return DeckDefinition('Activated companion',rows,['Activated Role Commander'])

    def game(self,seed,*,role='companion',invalid=False):
        decks={seat:self.deck(role=role if seat=='A' else None,invalid=invalid if seat=='A' else False) for seat in 'ABCD'}
        return CommanderSession.create(self.db,decks,first_player='A',seed=seed,
            config=GameConfig(seed=seed,semantic_policy='trusted_only',auto_pass_empty_priority=False))

    def test_exact_companion_source_and_native_requirement(self):
        from _quorune_rules_native import native_activated_companion_deck_valid
        source=self.db.lookup('Zirda, the Dawnwaker',fuzzy=False)
        options={'capability_registry':self.registry,'capability_profile':'commander_review'}
        result=compile_oracle_card(source,**options);self.assertEqual('exact',result.status,result.material_residuals)
        with patch('quorune.rules.activated_companion.native_activated_companion_body',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(source,**options).status)
        self.assertTrue(native_activated_companion_deck_valid([(True,True),(False,False)]))
        self.assertFalse(native_activated_companion_deck_valid([(True,True),(True,False)]))
        self.assertEqual(100,self.deck(role='companion').total_cards())
        self.assertNotEqual(deck_list_fingerprint(self.deck()),deck_list_fingerprint(self.deck(role='companion')))
        with self.assertRaisesRegex(ValueError,'activated ability'):self.game(920200,invalid=True)

    def test_public_outside_identity_sorcery_payment_once_and_replay(self):
        from quorune.rules.activated_companion import ROLE_FIELD
        game=self.game(920201)
        role=game.state.players['A'].stats[ROLE_FIELD]
        companion=game.state.cards[role['object_id']]
        self.assertEqual(('outside','A',False),(companion.zone,companion.owner,role['used']))
        for principal in ('pilot:A','pilot:B','spectator'):
            self.assertIn('Zirda, the Dawnwaker',json.dumps(game.packet(principal,full=True)))
        self.prepare(game,mana={'C':3});self.checkpoint(game)
        self.priority(game,'A')
        offers=game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        offer,=[row for row in offers if row['id']=='companion_to_hand:'+companion.ref]
        command={'action_id':offer['id'],'pay':'auto'}
        before=authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:B',command).ok);self.assertEqual(before,authoritative_state_hash(game.state))
        accepted=game.act('pilot:A',command);self.assertTrue(accepted.ok,accepted.summary)
        self.assertEqual('hand',game.state.cards[companion.object_id].zone)
        self.assertTrue(game.state.players['A'].stats[ROLE_FIELD]['used'])
        self.assertEqual([],game.state.stack);self.assertEqual(0,game.state.players['A'].mana_pool.get('C',0))
        self.priority(game,'A');offers=game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        self.assertFalse(any(row['id'].startswith('companion_to_hand:') for row in offers))
        self.replay(game,load=True)

    def test_no_off_turn_or_nonempty_stack_offer(self):
        game=self.game(920202);probe=self.add(game.engine,'Companion Timing Probe',zone='hand')
        self.assert_closed(game,probe)
        self.prepare(game,active='B',mana={'C':3,'W':1});self.checkpoint(game)
        self.priority(game,'A');rows=game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        self.assertFalse(any(row['id'].startswith('companion_to_hand:') for row in rows))
        self.replay(game,load=True)
        own=self.game(920203);spell=self.add(own.engine,'Companion Timing Probe',zone='hand')
        self.assert_closed(own,spell)
        self.prepare(own,mana={'C':3,'W':1});self.checkpoint(own)
        self.cast(own,'A',spell)
        self.priority(own,'A');rows=own.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        self.assertTrue(own.state.stack)
        self.assertFalse(any(row['id'].startswith('companion_to_hand:') for row in rows))
        self.replay(own,load=True)
