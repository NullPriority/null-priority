"""Beau has live copiable land-count stats and Bonny uses one declaration choice."""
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

TEXT=('Reach\nWhen Bonny Pall enters, create Beau, a legendary blue Ox creature token with "Beau\'s power and toughness are each equal to the number of lands you control."\n'
      'Whenever you attack, draw a card, then you may put a land card from your hand or graveyard onto the battlefield.')

class BonnyPallTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        cards.append({**base['cards'][0], 'oracle_id':'fcb811a8-c6e6-4bc4-b64b-8963a7183669','name':'Bonny Pall, Clearcutter',
            'type_line':'Legendary Creature — Giant Scout','mana_cost':'{3}{G}{U}{U}','cmc':6,'oracle_text':TEXT,
            'power':'6','toughness':'5','colors':['G','U'],'color_identity':['G','U'],'keywords':['Reach']})
        fixture=folder/'bonny.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        db=folder/'bonny.sqlite3';build_fixture_database([fixture],db);cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Bonny Pall',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_original_and_land_choice_grammar_fail_closed(self):
        record=self.db.lookup('Bonny Pall, Clearcutter',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.rules.hand_graveyard_land_entry.native_draw_hand_or_graveyard_land_text',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)
        with patch('_quorune_rules_native.native_legendary_live_token_shell',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_beau_tracks_lands_and_graveyard_choice_is_private_and_replayable(self):
        game=self.session(925231);source=self.add(game.engine,'Bonny Pall, Clearcutter',zone='hand')
        for i in range(2):self.add(game.engine,'Generic Bound Plains',ref='beau-initial-'+str(i))
        grave=self.add(game.engine,'Generic Bound Plains',zone='graveyard',ref='beau-graveyard-land')
        foreign=self.add(game.engine,'Generic Bound Plains',seat='B',zone='graveyard',ref='beau-foreign-land')
        hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='beau-private')
        self.assert_closed(game,source);self.prepare(game,mana={'C':3,'G':1,'U':2});self.checkpoint(game)
        self.cast(game,'A',source);self.assertIsNone(self.resolve(game))
        beau,=[c for c in game.state.cards.values() if c.is_token and c.zone=='battlefield' and c.printed_name=='Beau']
        self.assertEqual((2,2),(game.engine._numeric_stat(beau.object_id,'power'),game.engine._numeric_stat(beau.object_id,'toughness')))
        source=game.state.cards[source.object_id];source.acquired_control_turn_count=-1
        self.checkpoint(game);self.attack(game,[(source,'B')]);self.assertEqual(1,self.trigger_count(game,source))
        decision=self.resolve(game);self.assertIsNotNone(decision)
        packet=game.packet('pilot:A',full=True);self.assertIn(grave.ref,json.dumps(packet['decision']))
        self.assertNotIn(foreign.ref,json.dumps(packet['decision']))
        command={'action_id':'choose','card':grave.ref};before=authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:B',command).ok);self.assertEqual(before,authoritative_state_hash(game.state))
        game=self.replay(game,load=True);self.assertTrue(game.act('pilot:A',command).ok)
        self.assertEqual('battlefield',game.state.cards[grave.object_id].zone)
        self.assertEqual(3,game.engine._numeric_stat(beau.object_id,'power'))
        for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
            self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
        self.replay(game,load=True)
