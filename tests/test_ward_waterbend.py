"""Waterbend Ward payment and independently counted opponent draws."""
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

TEXT=('Flash\nWard—Waterbend {4}. (Whenever this creature becomes the target of a spell or ability an opponent '
      'controls, counter it unless that player pays {4}. They can tap their artifacts and creatures to help. Each one pays for {1}.)\n'
      'Whenever an opponent draws their second card each turn, you draw two cards.')

class WardWaterbendTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        def row(i,name,kind,text='',power=None,toughness=None):
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{922000+i:012d}',
                'name':name,'type_line':kind,'mana_cost':'{1}','cmc':1,'oracle_text':text,'power':power,
                'toughness':toughness,'colors':[],'color_identity':[],'keywords':[]}
        source=row(0,'The Unagi of Kyoshi Island','Legendary Creature — Serpent',TEXT,'5','5')
        source.update(oracle_id='be922360-ee9f-4cfb-bf10-d481c5de5cb1',colors=['U'],color_identity=['U'],keywords=['Flash','Ward'])
        cards.extend((source,row(1,'Ward Removal','Instant','Destroy target creature.'),
            row(2,'Ward Tap Artifact','Artifact'),row(3,'Ward Tap Artifact Creature','Artifact Creature — Construct',power='1',toughness='1'),
            row(4,'Two Draw Probe','Sorcery','Draw two cards.')))
        fixture=folder/'ward-waterbend.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        database=folder/'ward-waterbend.sqlite3';build_fixture_database([fixture],database)
        cls.db=CardDatabase(database);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Waterbend Ward',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_original_closes_flash_ward_and_opponent_draw(self):
        source=self.db.lookup('The Unagi of Kyoshi Island',fuzzy=False)
        opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(source,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('_quorune_rules_native.native_ward_waterbend_cost',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(source,**opts).status)

    def test_ward_payment_selects_distinct_controlled_artifacts_or_creatures_and_replays(self):
        for pay in (False,True):
            with self.subTest(pay=pay):
                game=self.session(922001+pay);ward=self.add(game.engine,'The Unagi of Kyoshi Island',seat='B')
                spell=self.add(game.engine,'Ward Removal',zone='hand')
                first=self.add(game.engine,'Ward Tap Artifact');second=self.add(game.engine,'Ward Tap Artifact Creature')
                foreign=self.add(game.engine,'Generic Bound Body',seat='C',ref='ward-foreign')
                hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='ward-private')
                self.assert_closed(game,ward);self.assert_closed(game,spell)
                self.prepare(game,mana={'C':3});self.checkpoint(game);self.cast(game,'A',spell,[ward.ref])
                target,=tuple(item for item in game.state.stack if item.card_object_id==spell.object_id)
                self.assertEqual('semantic.choice',self.resolve(game).kind)
                payload=game.packet('pilot:A',full=True)['decision']['ctx']
                self.assertEqual('waterbend',payload['payment_kind'])
                before=authoritative_state_hash(game.state)
                for refs in ([first.ref,first.ref],[first.ref,foreign.ref]):
                    denied=game.act('pilot:A',{'action_id':'choose','pay':True,'waterbend_cards':refs})
                    self.assertFalse(denied.ok);self.assertEqual(before,authoritative_state_hash(game.state))
                game=self.replay(game,load=True)
                selected=[first.ref,second.ref] if pay else []
                accepted=game.act('pilot:A',{'action_id':'choose','pay':pay,'waterbend_cards':selected})
                self.assertTrue(accepted.ok,accepted.summary)
                self.assertEqual(pay,game.state.cards[first.object_id].tapped)
                self.assertEqual(pay,game.state.cards[second.object_id].tapped)
                self.assertEqual(pay,any(item.ref==target.ref for item in game.state.stack))
                self.assertEqual(int(pay),sum(event.code=='cost.waterbend' for event in game.state.events))
                for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
                    self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
                self.assertIsNone(self.resolve(game));self.replay(game,load=True)

    def test_each_opponents_second_draw_triggers_once_and_controller_draw_is_private(self):
        game=self.session(922003);source=self.add(game.engine,'The Unagi of Kyoshi Island')
        draw=self.add(game.engine,'Two Draw Probe',seat='B',zone='hand')
        self.assert_closed(game,source);self.assert_closed(game,draw)
        self.prepare(game,active='B');game.state.players['B'].mana_pool['C']=1;self.checkpoint(game)
        before=len(game.state.players['A'].zones['hand']);self.cast(game,'B',draw);self.assertIsNone(self.resolve(game))
        self.assertEqual(before+2,len(game.state.players['A'].zones['hand']))
        self.replay(game,load=True)

class WardWaterbendScopeTests(unittest.TestCase):
    def test_native_closed_cost_and_candidate_union(self):
        from _quorune_rules_native import native_ward_waterbend_cost as parse,native_ward_waterbend_can_tap as legal
        self.assertEqual(4,parse('Ward—Waterbend {4}'))
        self.assertIsNone(parse('Ward—Waterbend {X}'));self.assertIsNone(parse('Ward—Waterbend {0}'))
        self.assertTrue(legal(True,True,False,False,True,True))
        self.assertTrue(legal(True,True,False,False,False,True))
        self.assertFalse(legal(True,True,True,False,True,False))
        self.assertFalse(legal(False,True,False,False,True,False))
