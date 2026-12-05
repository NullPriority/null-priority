"""First Shrine reveal, optional entry and typed non-Spirit block restrictions."""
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

class HeiBaiC10Tests(InheritedNativeFixture,unittest.TestCase):
    def test_reveal_native_response_rejects_changed_stack_and_malformed_selection(self):
        from types import SimpleNamespace
        from _quorune_rules_native import c10_shrine_response_valid
        effect = {'op': 'reveal_until_optional_shrine_entry', 'schema_version': 1, 'player': 'P',
                  '_stack_ref': 'S', '_selected': {'ref': 'R', 'identity': 'L'}}
        continuation = SimpleNamespace(stack_ref='S')
        self.assertTrue(c10_shrine_response_valid(effect, {'cards': ['R']}, continuation, ['R']))
        self.assertFalse(c10_shrine_response_valid(effect, {'cards': ['R']},
            SimpleNamespace(stack_ref='OTHER'), ['R']))
        self.assertFalse(c10_shrine_response_valid(effect, {'cards': [1]}, continuation, [1]))
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        shrine={**base['cards'][0],'oracle_id':'00000000-0000-4000-8000-000000930283','name':'C283 Shrine Witness',
            'type_line':'Legendary Enchantment — Shrine','mana_cost':'{G}','cmc':1,'oracle_text':'',
            'power':None,'toughness':None,'colors':['G'],'color_identity':['G'],'keywords':[]}
        second={**shrine,'oracle_id':'00000000-0000-4000-8000-000000930284','name':'C283 Second Shrine Witness'}
        extra=folder/'shrine-witness.json';extra.write_text(json.dumps({**base,'cards':[shrine,second],'rulings':[]},ensure_ascii=False),encoding='utf8')
        db=folder/'cards.sqlite3';build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/edhrec-c10-originals.json',extra],db);cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Shrine reveal',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_c283_original_and_both_native_grammar_mutations(self):
        record=self.db.lookup('Hei Bai, Forest Guardian',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.rules.shrine_reveal_entry.native_reveal_shrine_entry_shuffle_text',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)
        with patch('_quorune_rules_native.native_nonspirit_block_clause',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_c283_first_shrine_is_optional_and_shuffle_occurs_after_choice(self):
        for enter in (False,True):
            with self.subTest(enter=enter):
                game=self.session(930283+enter);source=self.add(game.engine,'Hei Bai, Forest Guardian',zone='hand')
                shrine=self.add(game.engine,'C283 Shrine Witness',zone='library',ref='first-shrine')
                self.add(game.engine,'Generic Bound Plains',zone='library',ref='revealed-before-shrine')
                hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='shrine-private')
                self.assert_closed(game,source);self.prepare(game,mana={'C':3,'G':1});self.checkpoint(game)
                before=game.state.players['A'].stats.get('shuffle_count',0);self.cast(game,'A',source);self.resolve_top(game)
                self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.choice')
                command={'action_id':'choose','cards':[shrine.ref] if enter else []};old=authoritative_state_hash(game.state)
                self.assertFalse(game.act('pilot:B',command).ok);self.assertEqual(old,authoritative_state_hash(game.state))
                game=self.replay(game,load=True);self.assertTrue(game.act('pilot:A',command).ok);self.assertIsNone(self.resolve(game))
                self.assertEqual('battlefield' if enter else 'library',game.state.cards[shrine.object_id].zone)
                self.assertEqual(before+1,game.state.players['A'].stats.get('shuffle_count',0))
                for principal in ('pilot:A','pilot:B','pilot:C','spectator'):self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
                self.replay(game,load=True)

    def test_c283_two_legendary_enchantments_create_two_restricted_spirits(self):
        from quorune.compiler.declaration_nodes import fixed_declaration_fragment_sequence
        game=self.session(930285);source=self.add(game.engine,'Hei Bai, Forest Guardian');source.acquired_control_turn_count=-1
        first=self.add(game.engine,'C283 Shrine Witness',ref='shrine-one');second=self.add(game.engine,'C283 Second Shrine Witness',ref='shrine-two')
        self.assert_closed(game,source);self.prepare(game,mana={'W':1,'U':1,'B':1,'R':1,'G':1});self.checkpoint(game);self.priority(game,'A')
        ability,=[a for a in game.engine._activated_abilities(source) if a.tap_source]
        self.assertTrue(game.act('pilot:A',{'action_id':f'activate:{source.ref}:{ability.ability_id}','pay':'auto'}).ok)
        game=self.replay(game,load=True);self.assertIsNone(self.resolve(game))
        spirits=[c for c in game.state.cards.values() if c.is_token and c.zone=='battlefield' and c.printed_name=='Spirit Token']
        self.assertEqual(2,len(spirits));self.assertEqual(2,len(fixed_declaration_fragment_sequence("This creature can't block or be blocked by non-Spirit creatures.")))
        self.replay(game,load=True)
