"""Aura-granted attack counters and post-placement power draw."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attachments import attach_objects
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database

TEXT=('Enchant creature\nWhen this Aura enters, put a +1/+1 counter on enchanted creature.\n'
      'Enchanted creature has "Whenever this creature attacks, double the number of +1/+1 counters on it. '
      'Then if it has power 10 or greater, draw a card."')

class LevelUpGrantedAttackTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        source={**base['cards'][0],'oracle_id':'88cd43ce-b168-45a4-8d29-6cac5ab42857','name':'Level Up',
            'type_line':'Enchantment — Aura','mana_cost':'{2}{G}','cmc':3,'oracle_text':TEXT,'power':None,'toughness':None,
            'colors':['G'],'color_identity':['G'],'keywords':['Enchant']}
        cards.append(source);fixture=folder/'level-up.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        database=folder/'level-up.sqlite3';build_fixture_database([fixture],database)
        cls.db=CardDatabase(database);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Level Up',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_original_aura_and_quoted_trigger_require_native_grammar(self):
        source=self.db.lookup('Level Up',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(source,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.compiler.level_up_granted_attack.native_level_up_granted_attack',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(source,**opts).status)

    def test_granted_trigger_controller_doubles_original_and_reads_resulting_power(self):
        for counters in (3,4):
            with self.subTest(counters=counters):
                game=self.session(922180+counters);aura=self.add(game.engine,'Level Up',seat='B')
                creature=self.add(game.engine,'Generic Bound Body');creature.acquired_control_turn_count=-1
                creature.counters['+1/+1']=counters
                attach_objects(game.state.cards,aura,creature,source_timestamp=aura.zone_timestamp,players=game.state.players)
                private=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='level-up-private')
                self.assert_closed(game,aura);self.prepare(game);self.checkpoint(game)
                before=len(game.state.players['A'].zones['hand']);other=len(game.state.players['B'].zones['hand'])
                self.attack(game,[(creature,'C')]);self.assertEqual(1,self.trigger_count(game,creature))
                game=self.replay(game,load=True);self.assertIsNone(self.resolve(game))
                self.assertEqual(2*counters,game.state.cards[creature.object_id].counters['+1/+1'])
                self.assertEqual(before+(counters==4),len(game.state.players['A'].zones['hand']))
                self.assertEqual(other,len(game.state.players['B'].zones['hand']))
                for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
                    self.assertNotIn(private.ref,json.dumps(game.packet(principal,full=True)))
                self.replay(game,load=True)

class LevelUpScopeTests(unittest.TestCase):
    def test_native_trigger_and_power_boundary(self):
        from _quorune_rules_native import native_level_up_granted_attack as parse,native_level_up_power_qualifies as qualifies
        text='Whenever this creature attacks, double the number of +1/+1 counters on it. Then if it has power 10 or greater, draw a card.'
        self.assertTrue(parse(text));self.assertFalse(parse(text.replace('10 or greater','9 or greater')))
        self.assertFalse(qualifies(9));self.assertTrue(qualifies(10));self.assertTrue(qualifies(11))
