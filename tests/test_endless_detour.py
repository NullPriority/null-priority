"""The target owner chooses the library edge for all three original domains."""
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


class EndlessDetourTests(InheritedNativeFixture,unittest.TestCase):
    def test_detour_native_choice_rejects_aliases_and_boolean_versions(self):
        from _quorune_rules_native import native_library_choice_answer, native_library_choice_target

        effect = {
            "op": "mixed_target_owner_library_position", "schema_version": 1,
            "player": "B", "controller": "A", "zone": "stack", "target": "spell-1",
            "stack_ref": "spell-1", "card": "original-card",
            "object_id": "object-1", "logical_object_id": "object-1@2",
        }
        self.assertEqual("spell-1", native_library_choice_target(effect, "B", "A"))
        self.assertEqual(("spell-1", "bottom"), native_library_choice_answer(effect, {"choice": "bottom"}, "A"))
        self.assertIsNone(native_library_choice_target({**effect, "target": "spell-2"}, "B", "A"))
        self.assertIsNone(native_library_choice_target({**effect, "schema_version": True}, "B", "A"))
        self.assertIsNone(native_library_choice_answer(effect, {"choice": "bottom", "card": "other"}, "A"))

    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        cards.append({**base['cards'][0],'oracle_id':'00000000-0000-4000-8000-000000928252','name':'Detour Witness',
            'type_line':'Instant','mana_cost':'{1}','cmc':1,'oracle_text':'Draw a card.',
            'power':None,'toughness':None,'colors':[],'color_identity':[],'keywords':[]})
        cards.append({**base['cards'][0],'oracle_id':'00000000-0000-4000-8000-000000928253','name':'Detour Bounce Witness',
            'type_line':'Instant','mana_cost':'{U}','cmc':1,'oracle_text':"Return target creature to its owner's hand.",
            'power':None,'toughness':None,'colors':['U'],'color_identity':['U'],'keywords':[]})
        fixture=folder/'detour.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]},ensure_ascii=False),encoding='utf8')
        db=folder/'detour.sqlite3';build_fixture_database([fixture, ROOT/'tests/fixtures/edhrec-c08-original-cards.json'], db);cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Endless Detour',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_detour_original_and_native_grammar_mutation(self):
        record=self.db.lookup('Endless Detour',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.rules.mixed_owner_library_choice.native_owner_library_mixed_text',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_owner_selects_edge_for_spell_permanent_and_graveyard_card(self):
        for domain,position in (('battlefield','top'),('graveyard','bottom'),('stack','top')):
            with self.subTest(domain=domain,position=position):
                game=self.session(928252+len(domain));spell=self.add(game.engine,'Endless Detour',zone='hand')
                target=self.add(game.engine,'Detour Witness' if domain=='stack' else 'Generic Bound Body',seat='B',zone='hand' if domain=='stack' else domain)
                land=self.add(game.engine,'Generic Bound Plains',seat='C');hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='detour-private')
                self.assert_closed(game,spell);self.prepare(game,mana={'G':1,'W':1,'U':1});game.state.players['B'].mana_pool['C']=1;self.checkpoint(game)
                if domain=='stack':
                    self.assert_closed(game,target);self.cast(game,'B',target);ref=game.state.stack[-1].ref
                else:ref=target.ref
                self.priority(game,'A');offer=next(a for a in game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if a['id']=='cast:'+spell.ref)
                self.assertNotIn(land.ref,offer['target_schema']['legal_refs'])
                result=game.act('pilot:A',{'action_id':offer['id'],'targets':[ref],'pay':'auto'});self.assertTrue(result.ok,result.summary)
                decision=self.resolve(game);self.assertIsNotNone(decision);self.assertEqual(['B'],decision.actors)
                command={'action_id':'choose','choice':position};before=authoritative_state_hash(game.state)
                self.assertFalse(game.act('pilot:A',command).ok);self.assertEqual(before,authoritative_state_hash(game.state))
                game=self.replay(game,load=True);self.assertTrue(game.act('pilot:B',command).ok);self.assertIsNone(self.resolve(game))
                self.assertEqual('library',game.state.cards[target.object_id].zone)
                library=game.state.players['B'].zones['library'];self.assertEqual(target.object_id,library[-1 if position=='top' else 0])
                for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
                    self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
                self.replay(game,load=True)

    def test_native_mixed_target_keeps_land_card_but_excludes_land_permanent(self):
        from _quorune_rules_native import native_owner_library_mixed_target
        self.assertTrue(native_owner_library_mixed_target('graveyard','card',True))
        self.assertTrue(native_owner_library_mixed_target('stack','spell',True))
        self.assertFalse(native_owner_library_mixed_target('battlefield','permanent',True))

    def test_lost_original_target_fizzles_without_owner_choice(self):
        game=self.session(928253);spell=self.add(game.engine,'Endless Detour',zone='hand')
        target=self.add(game.engine,'Generic Bound Body',seat='B');bounce=self.add(game.engine,'Detour Bounce Witness',seat='B',zone='hand')
        self.assert_closed(game,spell);self.assert_closed(game,bounce);self.prepare(game,mana={'G':1,'W':1,'U':1})
        game.state.players['B'].mana_pool['U']=1;self.checkpoint(game);self.cast(game,'A',spell,[target.ref])
        self.cast(game,'B',bounce,[target.ref]);self.resolve_top(game);game=self.replay(game,load=True)
        self.assertIsNone(self.resolve(game));self.assertEqual('hand',game.state.cards[target.object_id].zone)
        self.assertNotEqual('semantic.choice',getattr(game.state.pending_decision,'kind',None));self.replay(game,load=True)
