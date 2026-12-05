"""Hashaton copies only the committed discarded creature after its payment."""
import json,tempfile,unittest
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


class HashatonDiscardCopyTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        cards.append({**base['cards'][0],'oracle_id':'00000000-0000-4000-8000-000000928249','name':'Discard Witness',
            'type_line':'Artifact','mana_cost':'{1}','cmc':1,'oracle_text':'Discard a card: Draw a card.',
            'power':None,'toughness':None,'colors':[],'color_identity':[],'keywords':[]})
        cards.append({**base['cards'][0],'oracle_id':'00000000-0000-4000-8000-000000928248','name':'Discard Exile Witness',
            'type_line':'Instant','mana_cost':'{1}','cmc':1,'oracle_text':'Exile target card from a graveyard.',
            'power':None,'toughness':None,'colors':[],'color_identity':[],'keywords':[]})
        fixture=folder/'hashaton.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]},ensure_ascii=False),encoding='utf8')
        db=folder/'hashaton.sqlite3';build_fixture_database([fixture, ROOT/'tests/fixtures/edhrec-c08-original-cards.json'], db);cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Hashaton',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_discard_zombie_original_and_native_grammar_mutation(self):
        record=self.db.lookup("Hashaton, Scarab's Fist",fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.compiler.discarded_creature_zombie_copy.native_discard_creature_paid_zombie',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_creature_discard_copy_or_decline_and_replay(self):
        for pay in (False,True):
            with self.subTest(pay=pay):
                game=self.session(928249+pay);source=self.add(game.engine,"Hashaton, Scarab's Fist")
                feeder=self.add(game.engine,'Discard Witness');victim=self.add(game.engine,'Generic Bound Body',zone='hand',ref='hashaton-discarded')
                hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='hashaton-private')
                self.assert_closed(game,source);self.assert_closed(game,feeder);self.prepare(game,mana={'C':2,'U':1});self.checkpoint(game);self.priority(game,'A')
                action=next(a for a in game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if a['id'].startswith('activate:'+feeder.ref+':'))
                result=game.act('pilot:A',{'action_id':action['id'],'cost_cards':[victim.ref],'pay':'auto'});self.assertTrue(result.ok,result.summary)
                self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.choice')
                command={'action_id':'choose','pay':pay};before=authoritative_state_hash(game.state)
                self.assertFalse(game.act('pilot:B',command).ok);self.assertEqual(before,authoritative_state_hash(game.state))
                game=self.replay(game,load=True);result=game.act('pilot:A',command);self.assertTrue(result.ok,result.summary)
                self.resolve_top(game);tokens=[c for c in game.state.cards.values() if c.is_token and c.zone=='battlefield' and c.controller=='A']
                self.assertEqual(1 if pay else 0,len(tokens))
                if pay:
                    token=tokens[0];data=game.engine._effective_card_data(token);types,subtypes,_=game.engine._type_parts(data['type_line'])
                    self.assertTrue(token.tapped);self.assertIn('creature',types);self.assertEqual({'zombie'},subtypes)
                    self.assertEqual(('4','4'),(str(data['power']),str(data['toughness'])));self.assertEqual(['B'],list(data['colors']))
                for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
                    self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
                self.assertIsNone(self.resolve(game));self.replay(game,load=True)

    def test_paying_after_discarded_card_leaves_does_not_copy_its_new_incarnation(self):
        game=self.session(928251);source=self.add(game.engine,"Hashaton, Scarab's Fist")
        feeder=self.add(game.engine,'Discard Witness');victim=self.add(game.engine,'Generic Bound Body',zone='hand',ref='discard-stale-model')
        exile=self.add(game.engine,'Discard Exile Witness',seat='B',zone='hand')
        for card in (source,feeder,exile):self.assert_closed(game,card)
        self.prepare(game,mana={'C':2,'U':1});game.state.players['B'].mana_pool['C']=1;self.checkpoint(game);self.priority(game,'A')
        action=next(a for a in game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if a['id'].startswith('activate:'+feeder.ref+':'))
        self.assertTrue(game.act('pilot:A',{'action_id':action['id'],'cost_cards':[victim.ref],'pay':'auto'}).ok)
        self.cast(game,'B',exile,[victim.ref]);self.resolve_top(game)
        self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.choice')
        game=self.replay(game,load=True);self.assertTrue(game.act('pilot:A',{'action_id':'choose','pay':True}).ok)
        self.assertIsNone(self.resolve(game));self.assertEqual('exile',game.state.cards[victim.object_id].zone)
        self.assertFalse(any(c.is_token and c.controller=='A' and c.zone=='battlefield' for c in game.state.cards.values()))
        self.replay(game,load=True)
