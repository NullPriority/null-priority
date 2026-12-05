"""End-step modes repeat only actual per-player life events."""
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

class AstarionC10Tests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        witness={**base['cards'][0],'oracle_id':'00000000-0000-4000-8000-000000930284','name':'C284 Gain Witness',
            'type_line':'Instant','mana_cost':'{W}','cmc':1,'oracle_text':'You gain 3 life.',
            'power':None,'toughness':None,'colors':['W'],'color_identity':['W'],'keywords':[]}
        extra=folder/'gain-witness.json';extra.write_text(json.dumps({**base,'cards':[witness],'rulings':[]},ensure_ascii=False),encoding='utf8')
        db=folder/'cards.sqlite3';build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/edhrec-c10-originals.json',extra],db);cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('End step life',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_c284_original_and_native_mode_mutation(self):
        record=self.db.lookup('Astarion, the Decadent',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.rules.player_turn_life_repeat.native_turn_life_repeat_mode',return_value=0):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_c284_selected_mode_repeats_only_affected_player_actual_life(self):
        for mode in ('mode_1','mode_2'):
            with self.subTest(mode=mode):
                game=self.session(930284+(mode=='mode_2'));source=self.add(game.engine,'Astarion, the Decadent')
                loss=self.add(game.engine,'Generic Bound Draw Loss',zone='hand');gain=self.add(game.engine,'C284 Gain Witness',zone='hand')
                for card in (source,loss,gain):self.assert_closed(game,card)
                self.prepare(game,mana={'B':1,'W':1});self.checkpoint(game)
                self.cast(game,'A',loss,['B']);self.assertIsNone(self.resolve(game))
                self.cast(game,'A',gain);self.assertIsNone(self.resolve(game))
                before={p:game.state.players[p].life for p in 'ABCD'}
                self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.target')
                command={'action_id':'choose','modes':[mode],'targets':['B'] if mode=='mode_1' else []}
                old=authoritative_state_hash(game.state);self.assertFalse(game.act('pilot:C',command).ok);self.assertEqual(old,authoritative_state_hash(game.state))
                game=self.replay(game,load=True);self.assertTrue(game.act('pilot:A',command).ok);self.assertIsNone(self.resolve(game))
                self.assertEqual(before['B']-(2 if mode=='mode_1' else 0),game.state.players['B'].life)
                self.assertEqual(before['A']+(3 if mode=='mode_2' else 0),game.state.players['A'].life)
                self.assertEqual(before['C'],game.state.players['C'].life);self.replay(game,load=True)

    def test_c284_native_history_reduction_is_player_specific_and_fail_closed(self):
        from _quorune_rules_native import native_player_turn_life_sum
        self.assertEqual(5,native_player_turn_life_sum('B',[('B',2),('C',9),('B',3)]))
        self.assertEqual(0,native_player_turn_life_sum('A',[]))
        self.assertIsNone(native_player_turn_life_sum('B',[('B',-1)]))
