"""Both split faces use exact target roles and announced X."""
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


class ExpansionExplosionC8Tests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        def row(i,name,cost,cmc):return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{928245+i:012d}',
            'name':name,'type_line':'Instant','mana_cost':cost,'cmc':cmc,'oracle_text':'Draw a card.',
            'power':None,'toughness':None,'colors':[],'color_identity':[],'keywords':[]}
        cards.extend((row(1,'Small Spell Witness','{1}',1),row(2,'Large Spell Witness','{5}',5)))
        bounce=row(3,'Explosion Bounce Witness','{U}',1);bounce['oracle_text']="Return target creature to its owner's hand.";cards.append(bounce)
        fixture=folder/'expansion.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]},ensure_ascii=False),encoding='utf8')
        db=folder/'expansion.sqlite3';build_fixture_database([fixture, ROOT/'tests/fixtures/edhrec-c08-original-cards.json'], db);cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Expansion Explosion',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_both_faces_close_and_native_grammars_fail_closed(self):
        record=self.db.lookup('Expansion // Explosion',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals);self.assertEqual(2,len(ir.faces))
        with patch('quorune.rules.bounded_stack_copy.native_bounded_stack_copy',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)
        with patch('quorune.rules.announced_damage_draw.native_explosion_two_targets',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_explosion_two_roles_share_announced_x_and_replay(self):
        game=self.session(928245);spell=self.add(game.engine,'Expansion // Explosion',zone='hand')
        hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='explosion-private')
        self.assert_closed(game,spell);self.prepare(game,mana={'C':2,'U':2,'R':2});self.checkpoint(game)
        life=game.state.players['B'].life;hand=len(game.state.players['C'].zones['hand'])
        self.priority(game,'A');command={'action_id':f'cast:{spell.ref}:face:Explosion','x':2,'targets':['B','C'],'pay':'auto'}
        before=authoritative_state_hash(game.state);self.assertFalse(game.act('pilot:D',command).ok);self.assertEqual(before,authoritative_state_hash(game.state))
        result=game.act('pilot:A',command);self.assertTrue(result.ok,result.summary);game=self.replay(game,load=True);self.assertIsNone(self.resolve(game))
        self.assertEqual(life-2,game.state.players['B'].life);self.assertEqual(hand+2,len(game.state.players['C'].zones['hand']))
        for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
            self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
        self.replay(game,load=True)

    def test_expansion_copies_small_spell_and_replays(self):
        game=self.session(928246);spell=self.add(game.engine,'Expansion // Explosion',zone='hand')
        target=self.add(game.engine,'Small Spell Witness',seat='B',zone='hand')
        for card in (spell,target):self.assert_closed(game,card)
        self.prepare(game,mana={'U':2});game.state.players['B'].mana_pool['C']=1;self.checkpoint(game)
        hand={p:len(game.state.players[p].zones['hand']) for p in 'AB'};self.cast(game,'B',target)
        original=next(s.ref for s in game.state.stack if s.card_object_id==target.object_id)
        self.priority(game,'A');result=game.act('pilot:A',{'action_id':'cast:'+spell.ref,'face':'Expansion','targets':[original],'pay':'auto'})
        self.assertTrue(result.ok,result.summary);game=self.replay(game,load=True);self.assertIsNone(self.resolve(game))
        self.assertEqual(hand['A'],len(game.state.players['A'].zones['hand']))
        self.assertEqual(hand['B'],len(game.state.players['B'].zones['hand']))
        self.replay(game,load=True)

    def test_expansion_rejects_large_spell_and_keeps_stack_unchanged(self):
        game=self.session(928247);spell=self.add(game.engine,'Expansion // Explosion',zone='hand')
        target=self.add(game.engine,'Large Spell Witness',seat='B',zone='hand')
        self.assert_closed(game,spell);self.assert_closed(game,target);self.prepare(game,mana={'U':2})
        game.state.players['B'].mana_pool['C']=5;self.checkpoint(game);self.cast(game,'B',target)
        original=next(s.ref for s in game.state.stack if s.card_object_id==target.object_id)
        self.priority(game,'A');before=authoritative_state_hash(game.state)
        result=game.act('pilot:A',{'action_id':'cast:'+spell.ref,'face':'Expansion','targets':[original],'pay':'auto'})
        self.assertFalse(result.ok);self.assertEqual(before,authoritative_state_hash(game.state));self.replay(game,load=True)

    def test_explosion_surviving_player_role_draws_when_damage_target_leaves(self):
        game=self.session(928248);spell=self.add(game.engine,'Expansion // Explosion',zone='hand')
        target=self.add(game.engine,'Generic Bound Body',seat='B');bounce=self.add(game.engine,'Explosion Bounce Witness',seat='B',zone='hand')
        self.assert_closed(game,spell);self.assert_closed(game,bounce);self.prepare(game,mana={'C':2,'U':2,'R':2})
        game.state.players['B'].mana_pool['U']=1;self.checkpoint(game);hand=len(game.state.players['C'].zones['hand'])
        self.priority(game,'A');result=game.act('pilot:A',{'action_id':f'cast:{spell.ref}:face:Explosion','x':2,'targets':[target.ref,'C'],'pay':'auto'})
        self.assertTrue(result.ok,result.summary);self.cast(game,'B',bounce,[target.ref]);self.resolve_top(game)
        game=self.replay(game,load=True);self.assertIsNone(self.resolve(game))
        self.assertEqual('hand',game.state.cards[target.object_id].zone);self.assertEqual(hand+2,len(game.state.players['C'].zones['hand']))
        self.replay(game,load=True)
