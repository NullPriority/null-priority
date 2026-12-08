"""Counted public creature reveals retain the original cast X and replay boundary."""
import json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database

TEXT = ('When you cast this spell, reveal cards from the top of your library until you reveal X creature cards. '
        'Put all creature cards revealed this way into your graveyard, then put the rest on the bottom of your library in a random order.\n'
        "Old Stickfingers's power and toughness are each equal to the number of creature cards in your graveyard.")

class OldStickfingersC9Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(); folder = Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        witness={**base['cards'][0],'oracle_id':'00000000-0000-4000-8000-000000929274','name':'C274 Counter Witness',
            'type_line':'Instant','mana_cost':'{1}','cmc':1,'oracle_text':'Counter target spell.',
            'power':None,'toughness':None,'colors':[],'color_identity':[],'keywords':[]}
        extra=folder/'counter-witness.json';extra.write_text(json.dumps({**base,'cards':[witness],'rulings':[]},ensure_ascii=False),encoding='utf8')
        db=folder/'cards.sqlite3';build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/edhrec-c9-originals.json',extra],db);cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Counted reveal',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_c274_original_strict_compilation_and_native_mutation(self):
        record=self.db.lookup('Old Stickfingers',fuzzy=False); opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        result=compile_oracle_card(record,**opts); self.assertEqual('exact',result.status,result.material_residuals)
        with patch('quorune.compiler.cast_x_reveal_creatures.native_reveal_until_creatures_clause',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_c274_counted_reveal_stops_after_two_and_order_choice_replays(self):
        game=self.session(929274); source=self.add(game.engine,'Old Stickfingers',zone='hand')
        hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='stickfingers-private')
        lower=self.add(game.engine,'Generic Bound Body',zone='library',ref='stickfingers-below-prefix')
        last=self.add(game.engine,'Generic Bound Body',zone='library',ref='stickfingers-second')
        land=self.add(game.engine,'Generic Bound Plains',zone='library',ref='stickfingers-bottom')
        first=self.add(game.engine,'Generic Bound Body',zone='library',ref='stickfingers-first')
        self.assert_closed(game,source);self.prepare(game,mana={'C':2,'B':1,'G':1});self.checkpoint(game);self.priority(game,'A')
        command={'action_id':'cast:'+source.ref,'x':2,'pay':'auto'}
        before=authoritative_state_hash(game.state);self.assertFalse(game.act('pilot:B',command).ok);self.assertEqual(before,authoritative_state_hash(game.state))
        result=game.act('pilot:A',command);self.assertTrue(result.ok,result.summary)
        self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.choice')
        game=self.replay(game,load=True)
        result=game.act('pilot:A',{'action_id':'choose','cards':[first.ref,last.ref]});self.assertTrue(result.ok,result.summary)
        self.assertIsNone(self.resolve(game))
        for card in (first,last):self.assertEqual('graveyard',game.state.cards[card.object_id].zone)
        self.assertEqual('library',game.state.cards[land.object_id].zone);self.assertEqual('library',game.state.cards[lower.object_id].zone)
        for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
            self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
        self.replay(game,load=True)

    def test_c274_native_prefix_zero_exhaustion_and_negative_mutants(self):
        from _quorune_rules_native import native_reveal_until_count
        self.assertEqual(([],[]),native_reveal_until_count([True,False],0))
        self.assertEqual(([1,3],[0,2]),native_reveal_until_count([False,True,False,True,True],2))
        self.assertEqual(([1],[0]),native_reveal_until_count([False,True],3))
    def test_c274_countered_original_spell_keeps_cast_x_trigger(self):
        game=self.session(929275);source=self.add(game.engine,'Old Stickfingers',zone='hand')
        counter=self.add(game.engine,'C274 Counter Witness',seat='B',zone='hand')
        second=self.add(game.engine,'Generic Bound Body',zone='library',ref='c274-countered-second')
        first=self.add(game.engine,'Generic Bound Body',zone='library',ref='c274-countered-first')
        self.assert_closed(game,source);self.assert_closed(game,counter);self.prepare(game,mana={'C':2,'B':1,'G':1})
        game.state.players['B'].mana_pool['C']=1;self.checkpoint(game);self.priority(game,'A')
        self.assertTrue(game.act('pilot:A',{'action_id':'cast:'+source.ref,'x':2,'pay':'auto'}).ok)
        spell=next(item.ref for item in game.state.stack if item.card_object_id==source.object_id)
        self.cast(game,'B',counter,[spell]);self.resolve_top(game);self.assertEqual('graveyard',game.state.cards[source.object_id].zone)
        self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.choice')
        game=self.replay(game,load=True);self.assertTrue(game.act('pilot:A',{'action_id':'choose','cards':[first.ref,second.ref]}).ok)
        self.assertIsNone(self.resolve(game));self.assertEqual('graveyard',game.state.cards[first.object_id].zone)
        self.assertEqual('graveyard',game.state.cards[second.object_id].zone);self.replay(game,load=True)
