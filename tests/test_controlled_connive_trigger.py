"""Committed creature Connive triggers independently optional fixed mana."""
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

TEXT=('Flying\nWhenever Ultron attacks, he connives. (Draw a card, then discard a card. If you discarded a nonland card, '
      'put a +1/+1 counter on this creature.)\nWhenever a creature you control connives, you may pay {1}. '
      'If you do, create a 2/2 colorless Robot Villain artifact creature token.')

class ControlledConniveTriggerTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        def row(i,name,kind,cost,cmc,text='',power=None,toughness=None):
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{923800+i:012d}',
                'name':name,'type_line':kind,'mana_cost':cost,'cmc':cmc,'oracle_text':text,'power':power,
                'toughness':toughness,'colors':[],'color_identity':[],'keywords':[]}
        source=row(0,'Ultron, Unlimited','Legendary Artifact Creature — Robot Villain','{1}{U}{B}',3,TEXT,'2','2')
        source.update(oracle_id='436501ca-0998-43fc-975f-87c2d34caab3',colors=['B','U'],color_identity=['B','U'],keywords=['Flying','Connive'])
        cards.extend((source,row(1,'Connive Nonland','Instant','{1}',1,'You gain 1 life.'),))
        fixture=folder/'controlled-connive.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        database=folder/'controlled-connive.sqlite3';build_fixture_database([fixture],database)
        cls.db=CardDatabase(database);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Controlled Connive',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_original_attacking_connive_and_controlled_payment_are_independent(self):
        record=self.db.lookup('Ultron, Unlimited',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.compiler.controlled_connive_trigger.native_controlled_creature_connive_payment',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_own_attack_connive_and_separate_optional_payment_replay(self):
        for pay in (False,True):
            with self.subTest(pay=pay):
                game=self.session(923801+pay);source=self.add(game.engine,'Ultron, Unlimited');source.acquired_control_turn_count=-1
                card=self.add(game.engine,'Connive Nonland',zone='hand',ref='connive-private-discard')
                hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='connive-foreign-private')
                self.add(game.engine, 'Generic Bound Plains', ref='connive-payment-land')
                self.assert_closed(game,source);self.prepare(game);self.checkpoint(game)
                self.attack(game,[(source,'B')]);self.assertEqual('semantic.choice',self.resolve(game).kind)
                before=authoritative_state_hash(game.state)
                self.assertFalse(game.act('pilot:B',{'action_id':'choose','cards':[card.ref]}).ok)
                self.assertEqual(before,authoritative_state_hash(game.state));game=self.replay(game,load=True)
                result=game.act('pilot:A',{'action_id':'choose','cards':[card.ref]});self.assertTrue(result.ok,result.summary)
                self.assertEqual('semantic.choice',self.resolve(game).kind);game=self.replay(game,load=True)
                result=game.act('pilot:A',{'action_id':'choose','pay':pay});self.assertTrue(result.ok,result.summary)
                self.assertIsNone(self.resolve(game))
                robots=[c for c in game.state.cards.values() if c.is_token and c.zone=='battlefield' and c.controller=='A']
                self.assertEqual(int(pay),len(robots));self.assertEqual(1,game.state.cards[source.object_id].counters['+1/+1'])
                for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
                    self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
                self.replay(game,load=True)

class ControlledConniveScopeTests(unittest.TestCase):
    def test_native_occurrence_type_and_controller(self):
        from _quorune_rules_native import native_connive_creature_occurrence as matches
        self.assertTrue(matches(True,['artifact','creature']));self.assertFalse(matches(False,['creature']))
        self.assertFalse(matches(True,['artifact']))
