"""Distinct committed Pirate damage, not repeated hits or current subtype, gates control."""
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

class BeckettC10Tests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        pirate={**base['cards'][0],'oracle_id':'00000000-0000-4000-8000-000000930297','name':'C297 Pirate Witness',
            'type_line':'Creature — Human Pirate','mana_cost':'{U}','cmc':1,'oracle_text':'',
            'power':'2','toughness':'2','colors':['U'],'color_identity':['U'],'keywords':[]}
        extra=folder/'pirate-witness.json';extra.write_text(json.dumps({**base,'cards':[pirate],'rulings':[]},ensure_ascii=False),encoding='utf8')
        db=folder/'cards.sqlite3';build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/edhrec-c10-originals.json',extra],db);cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Pirate history',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_c297_pinned_original_and_native_control_mutation(self):
        record=self.db.lookup('Admiral Beckett Brass',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.rules.pirate_damage_control.native_pirate_damage_control_text',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_c297_three_actual_pirates_enable_one_opponent_permanent_control(self):
        game=self.session(930297);source=self.add(game.engine,'Admiral Beckett Brass')
        pirates=[self.add(game.engine,'C297 Pirate Witness',ref='beckett-pirate-'+str(i)) for i in range(3)]
        victim=self.add(game.engine,'Generic Bound Body',seat='B',ref='beckett-controlled-target')
        outsider=self.add(game.engine,'Generic Bound Body',seat='C',ref='beckett-unqualified-target')
        for card in pirates:card.acquired_control_turn_count=-1
        self.assert_closed(game,source);self.prepare(game);self.checkpoint(game)
        self.assertEqual(3,int(game.engine._effective_card_data(pirates[0])['power']))
        self.attack(game,[(card,'B') for card in pirates])
        self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.target')
        command={'action_id':'choose','targets':[victim.ref]};before=authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:C',command).ok);self.assertFalse(game.act('pilot:A',{'action_id':'choose','targets':[outsider.ref]}).ok)
        self.assertEqual(before,authoritative_state_hash(game.state));game=self.replay(game,load=True)
        self.assertTrue(game.act('pilot:A',command).ok);self.assertIsNone(self.resolve(game))
        self.assertEqual('A',game.state.cards[victim.object_id].controller);self.assertEqual('C',game.state.cards[outsider.object_id].controller)
        self.replay(game,load=True)

    def test_c297_repeated_one_source_does_not_count_as_three_pirates(self):
        from _quorune_rules_native import native_distinct_pirates_damaged_player
        rows=[('B','p1@0',True,True,1),('B','p1@0',True,True,1),('B','p2@0',True,True,1),
              ('B','p3@0',False,True,1),('C','p4@0',True,True,1)]
        self.assertEqual(2,native_distinct_pirates_damaged_player('B',rows))
        self.assertEqual(3,native_distinct_pirates_damaged_player('B',rows+[('B','p5@0',True,True,1)]))
