"""Committed other-Human entry is independent of the current battlefield."""
import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class EowynHumanHistoryTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        cards.append({**base['cards'][0],'oracle_id':'00000000-0000-4000-8000-000000928262','name':'Nonhuman Entry',
            'type_line':'Creature — Elf','mana_cost':'{W}','cmc':1,'oracle_text':'','power':'2','toughness':'2',
            'colors':['W'],'color_identity':['W'],'keywords':[]})
        cards.append({**base['cards'][0],'oracle_id':'00000000-0000-4000-8000-000000928263','name':'Human Departure Witness',
            'type_line':'Instant','mana_cost':'{1}','cmc':1,'oracle_text':'Destroy target creature.',
            'power':None,'toughness':None,'colors':[],'color_identity':[],'keywords':[]})
        fixture=folder/'eowyn.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]},ensure_ascii=False),encoding='utf8')
        db=folder/'eowyn.sqlite3';build_fixture_database([fixture, ROOT/'tests/fixtures/edhrec-c08-original-cards.json'], db);cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Éowyn',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_original_and_native_condition_mutations_fail_closed(self):
        record=self.db.lookup('Éowyn, Shieldmaiden',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        trigger, = (node for node in ir.faces[0].nodes if node.kind == 'triggered_ability')
        self.assertEqual(('create_token', 'apply_if_public_condition'), tuple(effect['op'] for effect in trigger.effects))
        self.assertEqual(6, trigger.effects[1]['condition']['amount'])
        with patch('_quorune_rules_native.native_eowyn_human_entry_condition',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_committed_other_human_creates_knights_then_checks_live_six(self):
        for starting,draw in ((1,False),(2,True)):
            with self.subTest(starting=starting):
                game=self.session(928262+starting);source=self.add(game.engine,'Éowyn, Shieldmaiden')
                for i in range(starting):self.add(game.engine,'Generic Bound Body',ref='eowyn-existing-'+str(i))
                newcomer=self.add(game.engine,'Generic Bound Body',zone='hand',ref='eowyn-entered-human')
                hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='eowyn-private')
                self.assert_closed(game,source);self.prepare(game,mana={'W':1});self.checkpoint(game)
                self.cast(game,'A',newcomer);self.assertIsNone(self.resolve(game))
                self.until(game,lambda s:s.state.step=='beginning_combat' and bool(s.state.stack))
                before=len(game.state.players['A'].zones['hand']);game=self.replay(game,load=True);self.assertIsNone(self.resolve(game))
                tokens=[c for c in game.state.cards.values() if c.is_token and c.zone=='battlefield' and c.controller=='A']
                self.assertEqual(2,len(tokens));self.assertTrue(all({'haste','trample'}<=game.engine._combat_keywords(c) for c in tokens))
                self.assertEqual(before+(1 if draw else 0),len(game.state.players['A'].zones['hand']))
                for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
                    self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
                self.replay(game,load=True)

    def test_nonhuman_and_original_source_do_not_count(self):
        from _quorune_rules_native import native_other_human_entry_indices
        rows=[('A','source@1',['human']),('A','elf@1',['elf']),('B','other@1',['human']),('A','other@1',['human'])]
        self.assertEqual([3],native_other_human_entry_indices('A','source@1',rows))

    def test_source_entry_alone_does_not_satisfy_other_human_condition(self):
        game=self.session(928266);source=self.add(game.engine,'Éowyn, Shieldmaiden',zone='hand')
        self.assert_closed(game,source);self.prepare(game,mana={'C':2,'U':1,'R':1,'W':1});self.checkpoint(game)
        self.cast(game,'A',source);self.assertIsNone(self.resolve(game))
        self.until(game,lambda s:s.state.step=='beginning_combat' and s.state.pending_decision is not None and s.state.pending_decision.kind=='priority')
        self.assertFalse(any(c.is_token and c.controller=='A' and c.zone=='battlefield' for c in game.state.cards.values()))
        self.assertEqual(0,self.trigger_count(game,source));self.replay(game,load=True)

    def test_other_human_still_counts_after_leaving_before_combat(self):
        game=self.session(928267);source=self.add(game.engine,'Éowyn, Shieldmaiden')
        newcomer=self.add(game.engine,'Generic Bound Body',zone='hand');removal=self.add(game.engine,'Human Departure Witness',seat='B',zone='hand')
        for card in (source,removal):self.assert_closed(game,card)
        self.prepare(game,mana={'W':1});game.state.players['B'].mana_pool['C']=1;self.checkpoint(game)
        self.cast(game,'A',newcomer);self.assertIsNone(self.resolve(game));self.cast(game,'B',removal,[newcomer.ref]);self.assertIsNone(self.resolve(game))
        self.until(game,lambda s:s.state.step=='beginning_combat' and bool(s.state.stack))
        game=self.replay(game,load=True);self.assertIsNone(self.resolve(game))
        self.assertEqual('graveyard',game.state.cards[newcomer.object_id].zone)
        self.assertEqual(2,sum(c.is_token and c.controller=='A' and c.zone=='battlefield' for c in game.state.cards.values()))
        self.replay(game,load=True)

    def test_legacy_history_does_not_invent_entry_subtype_facts(self):
        from quorune.model import TurnHistory
        from types import SimpleNamespace
        from quorune.public_history_query_model import matching_public_history_events
        from quorune.rules.human_entry_history import query
        game=self.session(928268);source=self.add(game.engine,'Éowyn, Shieldmaiden')
        newcomer=self.add(game.engine,'Generic Bound Body',zone='hand');self.assert_closed(game,source)
        self.prepare(game,mana={'W':1});self.checkpoint(game);self.cast(game,'A',newcomer);self.assertIsNone(self.resolve(game))
        data=game.state.turn_history.to_dict();self.assertEqual(1,data['entry_creature_subtype_history_version'])
        incomplete=dict(data);incomplete['events']=[{k:v for k,v in event.items() if k!='creature_subtypes'}
            if event['kind']=='permanent_entered' else dict(event) for event in data['events']]
        with self.assertRaises(ValueError):TurnHistory.from_dict(incomplete)
        incomplete.pop('entry_creature_subtype_history_version');legacy=TurnHistory.from_dict(incomplete)
        state = SimpleNamespace(turn_history=legacy, turn_sequence=legacy.turn_sequence)
        self.assertIsNone(matching_public_history_events(state, 'A', query(), source_incarnation=source.logical_object_id))
        self.replay(game,load=True)
