"""The source death can choose zero or one of two independently scoped Saga returns."""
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

class SatsukiC10Tests(InheritedNativeFixture,unittest.TestCase):
    def test_native_saga_modes_keep_target_and_exact_bounds(self):
        from quorune.rules.optional_saga_death_returns import effect, schema, matches_schema
        self.assertEqual('bounce', effect(1)['op'])
        self.assertEqual(['graveyard'], schema(2)['zones'])
        with self.assertRaises(ValueError):
            schema(3)
        self.assertFalse(matches_schema({'optional_saga_death_modes_version': True}))
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        saga={**base['cards'][0],'oracle_id':'00000000-0000-4000-8000-000000930299','name':'C299 Saga Witness',
            'type_line':'Enchantment — Saga','mana_cost':'{1}{W}','cmc':2,
            'oracle_text':'(As this Saga enters and after your draw step, add a lore counter. Sacrifice after III.)\nI — Draw a card.\nII — Draw a card.\nIII — Draw a card.',
            'power':None,'toughness':None,'colors':['W'],'color_identity':['W'],'keywords':[]}
        creature={**base['cards'][0],'oracle_id':'00000000-0000-4000-8000-000000930300','name':'C299 Enchantment Creature Witness',
            'type_line':'Enchantment Creature — Human','mana_cost':'{W}','cmc':1,'oracle_text':'Vigilance',
            'power':'2','toughness':'2','colors':['W'],'color_identity':['W'],'keywords':['Vigilance']}
        extra=folder/'saga-witness.json';extra.write_text(json.dumps({**base,'cards':[saga,creature],'rulings':[]},ensure_ascii=False),encoding='utf8')
        db=folder/'cards.sqlite3';build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/edhrec-c10-originals.json',extra],db);cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Saga returns',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_c299_pinned_original_and_native_return_mutation(self):
        record=self.db.lookup('Satsuki, the Living Lore',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.rules.optional_saga_death_returns.native_saga_optional_return_mode',return_value=0):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_c299_tap_adds_lore_and_queues_the_next_chapter(self):
        game=self.session(930299);source=self.add(game.engine,'Satsuki, the Living Lore');source.acquired_control_turn_count=-1
        saga=self.add(game.engine,'C299 Saga Witness');saga.counters['lore']=1
        self.assert_closed(game,source);self.assert_closed(game,saga);self.prepare(game);self.checkpoint(game);self.priority(game,'A')
        ability,=[a for a in game.engine._activated_abilities(source) if a.tap_source]
        command={'action_id':f'activate:{source.ref}:{ability.ability_id}'};self.assertTrue(game.act('pilot:A',command).ok)
        game=self.replay(game,load=True);self.resolve_top(game);self.assertEqual(2,game.state.cards[saga.object_id].counters['lore'])
        self.assertTrue(any(item.source_object_id==saga.object_id for item in game.state.stack));self.assertIsNone(self.resolve(game));self.replay(game,load=True)

    def test_c299_death_mode_zero_or_one_and_owned_graveyard_scope(self):
        for mode in (None,'mode_1','mode_2'):
            with self.subTest(mode=mode):
                game=self.session(930300+(0 if mode is None else 1 if mode=='mode_1' else 2))
                source=self.add(game.engine,'Satsuki, the Living Lore');battle=self.add(game.engine,'C299 Enchantment Creature Witness',ref='satsuki-battle')
                own=self.add(game.engine,'C299 Saga Witness',zone='graveyard',ref='satsuki-own-saga')
                other=self.add(game.engine,'C299 Saga Witness',seat='B',zone='graveyard',ref='satsuki-other-saga')
                removal=self.add(game.engine,'Murder',seat='B',zone='hand')
                for card in (source,battle,own,removal):self.assert_closed(game,card)
                self.prepare(game);game.state.players['B'].mana_pool.update({'C':1,'B':2});self.checkpoint(game)
                self.cast(game,'B',removal,[source.ref]);self.resolve_top(game)
                self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.target')
                targets=[] if mode is None else [battle.ref if mode=='mode_1' else own.ref]
                command={'action_id':'choose','modes':[] if mode is None else [mode],'targets':targets}
                before=authoritative_state_hash(game.state);self.assertFalse(game.act('pilot:C',command).ok)
                if mode=='mode_2':self.assertFalse(game.act('pilot:A',{**command,'targets':[other.ref]}).ok)
                self.assertEqual(before,authoritative_state_hash(game.state));game=self.replay(game,load=True)
                self.assertTrue(game.act('pilot:A',command).ok);self.assertIsNone(self.resolve(game))
                self.assertEqual('hand' if mode=='mode_1' else 'battlefield',game.state.cards[battle.object_id].zone)
                self.assertEqual('hand' if mode=='mode_2' else 'graveyard',game.state.cards[own.object_id].zone)
                self.assertEqual('graveyard',game.state.cards[other.object_id].zone);self.replay(game,load=True)
