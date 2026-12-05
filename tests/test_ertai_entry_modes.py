"""Optional entry modes retain their target's actual controller."""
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

TEXT=('Flash\nWhen Ertai Resurrected enters, choose up to one —\n'
      '• Counter target spell, activated ability, or triggered ability. Its controller draws a card.\n'
      '• Destroy another target creature or planeswalker. Its controller draws a card.')

class ErtaiEntryModesTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        def row(i,name,kind,cost,cmc,text='',power=None,toughness=None):
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{922600+i:012d}',
                'name':name,'type_line':kind,'mana_cost':cost,'cmc':cmc,'oracle_text':text,'power':power,
                'toughness':toughness,'colors':[],'color_identity':[],'keywords':[]}
        source=row(0,'Ertai Resurrected','Legendary Creature — Phyrexian Human Wizard','{2}{U}{B}',4,TEXT,'3','2')
        source.update(oracle_id='3d038f7c-95fa-4b71-8f74-b9b4dd45cde0',colors=['U','B'],color_identity=['U','B'],keywords=['Flash'])
        cards.extend((source,row(1,'Ertai Opponent Spell','Instant','{1}',1,'You gain 1 life.'),))
        fixture=folder/'ertai.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        database=folder/'ertai.sqlite3';build_fixture_database([fixture],database)
        cls.db=CardDatabase(database);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Ertai entry choices',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_original_modes_require_exact_native_body(self):
        record=self.db.lookup('Ertai Resurrected',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.rules.ertai_entry_modes.native_ertai_entry_mode',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_destroy_mode_excludes_source_and_target_controller_draws(self):
        game=self.session(922601);source=self.add(game.engine,'Ertai Resurrected',zone='hand')
        target=self.add(game.engine,'Generic Bound Body',seat='B',ref='ertai-victim')
        hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='ertai-private')
        self.assert_closed(game,source);self.prepare(game,mana={'C':2,'U':1,'B':1});self.checkpoint(game)
        before=len(game.state.players['B'].zones['hand']);self.cast(game,'A',source);self.resolve_top(game)
        self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.target')
        command={'action_id':'choose','modes':['mode_2'],'targets':[target.ref]}
        state=authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:A',{**command,'targets':[source.ref]}).ok)
        self.assertFalse(game.act('pilot:B',command).ok);self.assertEqual(state,authoritative_state_hash(game.state))
        game=self.replay(game,load=True);accepted=game.act('pilot:A',command);self.assertTrue(accepted.ok,accepted.summary)
        self.assertIsNone(self.resolve(game));self.assertEqual('graveyard',game.state.cards[target.object_id].zone)
        self.assertEqual(before+1,len(game.state.players['B'].zones['hand']))
        for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
            self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
        self.replay(game,load=True)

    def test_counter_mode_targets_a_stack_spell_and_its_controller_draws(self):
        game=self.session(922603);source=self.add(game.engine,'Ertai Resurrected',zone='hand')
        spell=self.add(game.engine,'Ertai Opponent Spell',seat='B',zone='hand')
        self.assert_closed(game,source);self.assert_closed(game,spell)
        self.prepare(game,active='B',mana={'C':2,'U':1,'B':1});game.state.players['B'].mana_pool['C']=1;self.checkpoint(game)
        self.cast(game,'B',spell);target=next(i for i in game.state.stack if i.card_object_id==spell.object_id)
        before=len(game.state.players['B'].zones['hand']);self.cast(game,'A',source);self.resolve_top(game)
        self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.target')
        command={'action_id':'choose','modes':['mode_1'],'targets':[target.ref]}
        game=self.replay(game,load=True);result=game.act('pilot:A',command);self.assertTrue(result.ok,result.summary)
        self.assertIsNone(self.resolve(game));self.assertEqual('graveyard',game.state.cards[spell.object_id].zone)
        self.assertEqual(before+1,len(game.state.players['B'].zones['hand']));self.replay(game,load=True)

    def test_no_mode_resolves_without_target_or_draw(self):
        game=self.session(922602);source=self.add(game.engine,'Ertai Resurrected',zone='hand')
        self.assert_closed(game,source);self.prepare(game,mana={'C':2,'U':1,'B':1});self.checkpoint(game)
        before={s:len(game.state.players[s].zones['hand']) for s in 'ABCD'}
        self.cast(game,'A',source);self.resolve_top(game)
        self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.target')
        result=game.act('pilot:A',{'action_id':'choose','modes':[],'targets':[]});self.assertTrue(result.ok,result.summary)
        self.assertIsNone(self.resolve(game));self.assertEqual(before['B'],len(game.state.players['B'].zones['hand']))
        self.replay(game,load=True)

class ErtaiEntryModeScopeTests(unittest.TestCase):
    def test_native_both_exact_modes(self):
        from _quorune_rules_native import native_ertai_entry_mode as mode
        first='Counter target spell, activated ability, or triggered ability. Its controller draws a card.'
        second='Destroy another target creature or planeswalker. Its controller draws a card.'
        self.assertEqual(1,mode(first));self.assertEqual(2,mode(second));self.assertIsNone(mode(second.replace('another target','target')))
