"""Command-zone Dragon discount and sealed declared-attacker draw count."""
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

class UrDragonC10Tests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        dragon={**base['cards'][0],'oracle_id':'00000000-0000-4000-8000-000000930298','name':'C298 Dragon Witness',
            'type_line':'Creature — Dragon','mana_cost':'{2}{R}','cmc':3,'oracle_text':'',
            'power':'2','toughness':'2','colors':['R'],'color_identity':['R'],'keywords':[]}
        extra=folder/'dragon-witness.json';extra.write_text(json.dumps({**base,'cards':[dragon],'rulings':[]},ensure_ascii=False),encoding='utf8')
        db=folder/'cards.sqlite3';build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/edhrec-c10-originals.json',extra],db);cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Dragon declaration',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_c298_original_and_both_native_authority_mutations(self):
        record=self.db.lookup('The Ur-Dragon',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.rules.eminence_dragon_cost.native_eminence_dragon_source',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)
        with patch('quorune.rules.dragon_attack_hand_entry.native_attack_draw_permanent_body',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_c298_command_zone_reduces_other_dragon_cast_cost(self):
        game=self.session(930298);source=self.add(game.engine,'The Ur-Dragon',zone='command')
        dragon=self.add(game.engine,'C298 Dragon Witness',zone='hand');self.assert_closed(game,source);self.assert_closed(game,dragon)
        self.prepare(game,mana={'C':1,'R':1});self.checkpoint(game);self.cast(game,'A',dragon)
        game=self.replay(game,load=True);self.assertIsNone(self.resolve(game))
        self.assertEqual('battlefield',game.state.cards[dragon.object_id].zone);self.assertEqual('command',game.state.cards[source.object_id].zone)
        self.replay(game,load=True)

    def test_c298_one_attack_batch_draws_each_declared_dragon_and_enters_one_private_permanent(self):
        game=self.session(930299);source=self.add(game.engine,'The Ur-Dragon')
        dragons=[self.add(game.engine,'C298 Dragon Witness',ref='ur-dragon-attacker-'+str(i)) for i in range(2)]
        entrant=self.add(game.engine,'Generic Bound Body',zone='hand',ref='ur-private-entrant')
        for card in dragons:card.acquired_control_turn_count=-1
        self.assert_closed(game,source);self.assert_closed(game,entrant);self.prepare(game);self.checkpoint(game)
        before=len(game.state.players['A'].zones['hand']);self.attack(game,[(dragons[0],'B'),(dragons[1],'C')])
        self.assertEqual(1,sum(item.source_object_id==source.object_id for item in game.state.stack))
        self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.choice')
        self.assertEqual(before+2,len(game.state.players['A'].zones['hand']))
        command={'action_id':'choose','card':entrant.ref};old=authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:B',command).ok);self.assertEqual(old,authoritative_state_hash(game.state))
        self.assertNotIn(entrant.ref,json.dumps(game.packet('pilot:B',full=True)))
        game=self.replay(game,load=True);self.assertTrue(game.act('pilot:A',command).ok);self.assertIsNone(self.resolve(game))
        self.assertEqual('battlefield',game.state.cards[entrant.object_id].zone);self.assertEqual(before+1,len(game.state.players['A'].zones['hand']))
        self.replay(game,load=True)
