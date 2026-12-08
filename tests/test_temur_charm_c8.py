"""Temur Charm keeps all three independent modal roles."""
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


class TemurCharmC8Tests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        cards.append({**base['cards'][0],'oracle_id':'00000000-0000-4000-8000-000000928256','name':'Temur Witness',
            'type_line':'Creature — Giant','mana_cost':'{1}','cmc':1,'oracle_text':'','power':'4','toughness':'4',
            'colors':[],'color_identity':[],'keywords':[]})
        cards.append({**base['cards'][0],'oracle_id':'00000000-0000-4000-8000-000000928255','name':'Temur Counter Witness',
            'type_line':'Instant','mana_cost':'{1}','cmc':1,'oracle_text':'Draw a card.','power':None,'toughness':None,
            'colors':[],'color_identity':[],'keywords':[]})
        fixture=folder/'temur.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        db=folder/'temur.sqlite3';build_fixture_database([fixture, ROOT/'tests/fixtures/edhrec-c08-original-cards.json'], db);cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Temur Charm',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def cast_mode(self,game,card,mode,targets=()):
        self.priority(game,'A');payload={'action_id':'cast:'+card.ref,'modes':[mode],'targets':list(targets),'pay':'auto'}
        result=game.act('pilot:A',payload);self.assertTrue(result.ok,result.summary)

    def test_exact_modes_and_power_grammar_mutation(self):
        record=self.db.lookup('Temur Charm',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.compiler.power_limited_blockers.native_small_creatures_cannot_block',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_fight_first_increases_the_fighter_before_damage_and_replays(self):
        game=self.session(928256);spell=self.add(game.engine,'Temur Charm',zone='hand')
        fighter=self.add(game.engine,'Generic Bound Body');opponent=self.add(game.engine,'Temur Witness',seat='B')
        self.assert_closed(game,spell);self.prepare(game,mana={'G':1,'U':1,'R':1});self.checkpoint(game)
        self.cast_mode(game,spell,'mode_1',[fighter.ref,opponent.ref]);game=self.replay(game,load=True);self.assertIsNone(self.resolve(game))
        current = game.state.cards[fighter.object_id]
        self.assertEqual('battlefield', current.zone)
        self.assertEqual(4, current.marked_damage)
        self.assertEqual(3,game.state.cards[opponent.object_id].marked_damage);self.replay(game,load=True)

    def test_blocking_restriction_tracks_current_power_and_replays(self):
        from quorune.rules.temporary_declaration_restrictions import current_declaration_restrictions
        game=self.session(928257);spell=self.add(game.engine,'Temur Charm',zone='hand')
        small=self.add(game.engine,'Generic Bound Body',seat='B');large=self.add(game.engine,'Temur Witness',seat='C')
        hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='temur-private')
        self.assert_closed(game,spell);self.prepare(game,mana={'G':1,'U':1,'R':1});self.checkpoint(game)
        self.cast_mode(game,spell,'mode_3');self.assertIsNone(self.resolve(game))
        blocked={entry.source.ref for entry in current_declaration_restrictions(game.engine) if entry.template.template_id=='intrinsic-block-prohibition-v1'}
        self.assertIn(small.ref,blocked);self.assertNotIn(large.ref,blocked)
        small=game.state.cards[small.object_id];small.counters['+1/+1']=2
        self.checkpoint(game);blocked={entry.source.ref for entry in current_declaration_restrictions(game.engine) if entry.template.template_id=='intrinsic-block-prohibition-v1'}
        self.assertNotIn(small.ref,blocked)
        for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
            self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
        self.replay(game,load=True)

    def test_counter_unless_three_preserves_spell_controller_choice(self):
        game=self.session(928258);spell=self.add(game.engine,'Temur Charm',zone='hand')
        other=self.add(game.engine,'Temur Counter Witness',seat='B',zone='hand')
        self.assert_closed(game,spell);self.assert_closed(game,other);self.prepare(game,mana={'G':1,'U':1,'R':1})
        game.state.players['B'].mana_pool['C']=1;self.checkpoint(game)
        self.cast(game,'B',other);target=game.state.stack[-1].ref
        self.cast_mode(game,spell,'mode_2',[target]);game=self.replay(game,load=True)
        decision=self.resolve(game)
        if decision is not None:
            result=game.act('pilot:B',{'action_id':'choose','pay':False});self.assertTrue(result.ok,result.summary)
            self.assertIsNone(self.resolve(game))
        self.assertEqual('graveyard',game.state.cards[other.object_id].zone)
        self.replay(game,load=True)
