"""Pinned Zack activation preserves all counter and original Equipment identities."""
import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attachments import attach_objects
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database

class ZackFairC10Tests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        equipment={**base['cards'][0],'oracle_id':'00000000-0000-4000-8000-000000930289','name':'C289 Equipment Witness',
            'type_line':'Artifact — Equipment','mana_cost':'{1}','cmc':1,'oracle_text':'Equip {1}',
            'power':None,'toughness':None,'colors':[],'color_identity':[],'keywords':['Equip']}
        extra=folder/'equipment.json';extra.write_text(json.dumps({**base,'cards':[equipment],'rulings':[]},ensure_ascii=False),encoding='utf8')
        db=folder/'cards.sqlite3';build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/edhrec-c10-originals.json',ROOT/'tests/fixtures/combat-d20-token-count-cards.json',extra],db)
        cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Counter inheritance',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_c289_original_exact_grammar_and_authority_mutation(self):
        record=self.db.lookup('Zack Fair',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        self.assertEqual('exact',compile_oracle_card(record,**opts).status)
        with patch('quorune.rules.sacrificed_source_inheritance.native_sacrificed_equipment_result_source',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_c289_actual_sacrifice_retains_every_counter_and_original_equipment(self):
        game=self.session(930289);source=self.add(game.engine,'Zack Fair');target=self.add(game.engine,'Generic Bound Body')
        first=self.add(game.engine,'C289 Equipment Witness',ref='zack-original-one')
        second=self.add(game.engine,'C289 Equipment Witness',seat='B',ref='zack-original-two')
        source.counters.update({'+1/+1':2,'flying':1,'stun':2,'shield':1})
        attach_objects(game.state.cards,first,source,source_timestamp=1,players=game.state.players)
        attach_objects(game.state.cards,second,source,source_timestamp=2,players=game.state.players)
        self.assert_closed(game,source);self.prepare(game,mana={'C':1});self.checkpoint(game);self.priority(game,'A')
        ability,=[a for a in game.engine._activated_abilities(source) if a.sacrifice_source]
        command={'action_id':f'activate:{source.ref}:{ability.ability_id}','targets':[target.ref],'pay':'auto'}
        before=authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:B',command).ok);self.assertEqual(before,authoritative_state_hash(game.state))
        self.assertTrue(game.act('pilot:A',command).ok);self.assertEqual('graveyard',game.state.cards[source.object_id].zone)
        game=self.replay(game,load=True)
        self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.choice')
        self.assertEqual(2,game.state.cards[target.object_id].counters['+1/+1'])
        self.assertEqual(1,game.state.cards[target.object_id].counters['flying'])
        self.assertEqual(2,game.state.cards[target.object_id].counters['stun'])
        self.assertEqual(1,game.state.cards[target.object_id].counters['shield'])
        self.assertTrue(game.act('pilot:A',{'action_id':'choose','objects':[second.ref]}).ok)
        self.assertEqual(target.object_id,game.state.cards[second.object_id].attached_to)
        self.assertIsNone(game.state.cards[first.object_id].attached_to);self.replay(game,load=True)

    def test_c289_native_snapshot_rejects_duplicate_and_invalid_facts(self):
        from _quorune_rules_native import native_sacrificed_source_facts_valid
        self.assertTrue(native_sacrificed_source_facts_valid([('+1/+1',2),('flying',1)],[('one','one@1')]))
        self.assertFalse(native_sacrificed_source_facts_valid([('+1/+1',-1)],[]))
        self.assertFalse(native_sacrificed_source_facts_valid([],[('one','one@1'),('one','one@1')]))

    def test_c289_removed_target_counters_and_equipment_are_not_reassigned(self):
        game=self.session(930291);source=self.add(game.engine,'Zack Fair');target=self.add(game.engine,'Generic Bound Body')
        equipment=self.add(game.engine,'C289 Equipment Witness',ref='zack-stale-equipment')
        bounce=self.add(game.engine,'Unsummon',seat='B',zone='hand');self.add(game.engine,'Island',seat='B')
        source.counters.update({'+1/+1':3,'flying':1})
        attach_objects(game.state.cards,equipment,source,source_timestamp=1,players=game.state.players)
        self.assert_closed(game,source);self.assert_closed(game,bounce);self.prepare(game,mana={'C':1});self.checkpoint(game);self.priority(game,'A')
        ability,=[a for a in game.engine._activated_abilities(source) if a.sacrifice_source]
        self.assertTrue(game.act('pilot:A',{'action_id':f'activate:{source.ref}:{ability.ability_id}',
            'targets':[target.ref],'pay':'auto'}).ok)
        self.cast(game,'B',bounce,[target.ref]);self.assertIsNone(self.resolve(game));game=self.replay(game,load=True)
        self.assertIsNone(self.resolve(game));self.assertEqual('hand',game.state.cards[target.object_id].zone)
        self.assertIsNone(game.state.cards[equipment.object_id].attached_to);self.replay(game,load=True)
