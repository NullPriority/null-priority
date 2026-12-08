"""Hazel's variable mana payment and current target-token copy count."""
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

TEXT=("{T}, Pay 2 life, Tap X untapped tokens you control: Add X mana in any combination of colors.\n"
      "At the beginning of your end step, create a token that's a copy of target token you control. If that token is a Squirrel, instead create two tokens that are copies of it.")

class HazelRootbloomTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        cards.append({**base['cards'][0],'oracle_id':'845b40b1-dc09-44fa-9910-22544c1424ba','name':'Hazel of the Rootbloom',
            'type_line':'Legendary Creature — Squirrel Druid','mana_cost':'{2}{B}{G}','cmc':4,'oracle_text':TEXT,
            'power':'3','toughness':'5','colors':['B','G'],'color_identity':['B','G'],'keywords':[]})
        fixture=folder/'hazel.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        db=folder/'hazel.sqlite3';build_fixture_database([fixture],db);cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Hazel Rootbloom',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def create(self,game,seat,name,subtype):
        ref,=game.engine.create_token(seat,name=name,characteristics={'type_line':'Token Creature — '+subtype,
            'power':'1','toughness':'1','colors':[]})
        return game.engine._resolve_object(seat,ref,zones={'battlefield'})

    def test_original_and_exact_native_grammar(self):
        record=self.db.lookup('Hazel of the Rootbloom',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.compiler.token_tap_mana_nodes.native_hazel_mana_line',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)
        with patch('quorune.rules.squirrel_token_copy.native_squirrel_token_copy_text',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_variable_tap_life_and_multicolor_payment_roll_back(self):
        game=self.session(925232);source=self.add(game.engine,'Hazel of the Rootbloom');source.acquired_control_turn_count=-1
        one=self.create(game,'A','First Token','Squirrel');two=self.create(game,'A','Second Token','Elf');foreign=self.create(game,'B','Foreign Token','Squirrel')
        self.assert_closed(game,source);self.prepare(game);self.checkpoint(game);self.priority(game,'A')
        action=next(row for row in game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if row['id'].startswith('activate:'+source.ref+':'))
        command={'action_id':action['id'],'tap_token_cards':[one.ref,two.ref],'mana_output':{'U':1,'G':1}}
        life=game.state.players['A'].life;before=authoritative_state_hash(game.state)
        for bad in ([one.ref,one.ref],[one.ref,foreign.ref]):
            self.assertFalse(game.act('pilot:A',{**command,'tap_token_cards':bad}).ok)
            self.assertEqual(before,authoritative_state_hash(game.state))
        self.assertFalse(game.act('pilot:A',{**command,'mana_output':{'U':1}}).ok);self.assertEqual(before,authoritative_state_hash(game.state))
        self.assertTrue(game.act('pilot:A',command).ok)
        self.assertEqual(life-2,game.state.players['A'].life)
        self.assertTrue(game.state.cards[source.object_id].tapped);self.assertTrue(game.state.cards[one.object_id].tapped);self.assertTrue(game.state.cards[two.object_id].tapped)
        self.assertEqual(1,game.state.players['A'].mana_pool['U']);self.assertEqual(1,game.state.players['A'].mana_pool['G'])
        self.replay(game,load=True)

    def test_copy_count_reads_current_effective_subtype_once(self):
        from _quorune_rules_native import native_squirrel_token_copy_count,native_hazel_payment
        self.assertEqual(2,native_squirrel_token_copy_count(['creature','squirrel']))
        self.assertEqual(1,native_squirrel_token_copy_count(['elf']))
        self.assertIsNone(native_hazel_payment(['a','a'],[('G',2)],[('a','a@0')]))
        self.assertIsNone(native_hazel_payment(['a'],[('C',1)],[('a','a@0')]))
        self.assertEqual([],native_hazel_payment([],[],[]))

    def test_end_step_squirrel_and_non_squirrel_copy_exactly_once_and_replay(self):
        for subtype,expected in (('Squirrel',2),('Elf',1)):
            with self.subTest(subtype=subtype):
                game=self.session(925233+expected);source=self.add(game.engine,'Hazel of the Rootbloom')
                token=self.create(game,'A','Original Model',subtype);foreign=self.create(game,'B','Foreign Model','Squirrel')
                hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='hazel-private')
                self.assert_closed(game,source);self.prepare(game);self.checkpoint(game)
                self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.target')
                group,=game.packet('pilot:A',full=True)['decision']['ctx']['target_schema']['groups']
                self.assertIn(token.ref,group['legal_refs']);self.assertNotIn(foreign.ref,group['legal_refs'])
                game=self.replay(game,load=True);self.target(game,'A',[token.ref]);self.assertIsNone(self.resolve(game))
                copies=[c for c in game.state.cards.values() if c.is_token and c.zone=='battlefield' and c.controller=='A' and c.object_id!=token.object_id]
                self.assertEqual(expected,len(copies))
                for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
                    self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
                self.replay(game,load=True)
