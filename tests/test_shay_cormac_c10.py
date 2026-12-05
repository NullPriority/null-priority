"""Layered defense removal and original targeted-creature bounty events."""
import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import ProtectionSpec,canonical_ability_fragments
from quorune.trigger_participation import WardSpec
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database

class ShayCormacC10Tests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        protected={**base['cards'][0],'oracle_id':'00000000-0000-4000-8000-000000930286','name':'C286 Protected Witness',
            'type_line':'Creature — Human','mana_cost':'{1}','cmc':1,
            'oracle_text':'Hexproof\nIndestructible\nShroud\nWard {2}\nProtection from white',
            'power':'2','toughness':'2','colors':[],'color_identity':[],
            'keywords':['Hexproof','Indestructible','Shroud','Ward','Protection']}
        later={**protected,'oracle_id':'00000000-0000-4000-8000-000000930287','name':'C286 Later Flash Witness',
            'oracle_text':'Flash\n'+protected['oracle_text'],'keywords':['Flash',*protected['keywords']]}
        extra=folder/'defense-witness.json';extra.write_text(json.dumps({**base,'cards':[protected,later],'rulings':[]},ensure_ascii=False),encoding='utf8')
        db=folder/'cards.sqlite3';build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/edhrec-c10-originals.json',extra],db);cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Bounty and defenses',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_c286_original_and_native_grammar_mutations(self):
        record=self.db.lookup('Shay Cormac',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        death, = (node for node in ir.faces[0].nodes if node.event == 'creature.dies')
        self.assertIn('trigger.event.counter_qualified_zone_change', death.capability_dependencies)
        for owner in ('quorune.rules.opponent_defensive_removal.native_remove_defensive_opponents_text',
                      'quorune.rules.bounty_target_and_death.native_opponent_target_bounty_text'):
            with patch(owner,return_value=None):self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_c286_defenses_removed_then_bounty_and_death_counters_commit(self):
        game=self.session(930286);source=self.add(game.engine,'Shay Cormac')
        victim=self.add(game.engine,'C286 Protected Witness',seat='B',ref='shay-protected')
        removal=self.add(game.engine,'Murder',zone='hand');self.assert_closed(game,source);self.assert_closed(game,victim);self.assert_closed(game,removal)
        self.prepare(game,mana={'C':2,'B':2});self.checkpoint(game);self.priority(game,'A')
        old=authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:A',{'action_id':'cast:'+removal.ref,'targets':[victim.ref],'pay':'auto'}).ok)
        self.assertEqual(old,authoritative_state_hash(game.state))
        ability,=[a for a in game.engine._activated_abilities(source) if a.cost_text=='{1}']
        self.assertTrue(game.act('pilot:A',{'action_id':f'activate:{source.ref}:{ability.ability_id}','pay':'auto'}).ok)
        game=self.replay(game,load=True);self.assertIsNone(self.resolve(game))
        data=game.engine._effective_card_data(game.state.cards[victim.object_id]);labels={str(k).casefold() for k in data.get('keywords',())}
        self.assertFalse({'hexproof','indestructible','shroud'}&labels)
        self.assertFalse(any(isinstance(f,(ProtectionSpec,WardSpec)) for f in canonical_ability_fragments(data.get('ability_fragments',()))))
        self.cast(game,'A',removal,[victim.ref]);self.resolve_top(game)
        self.assertEqual(1,game.state.cards[victim.object_id].counters['bounty'])
        game=self.replay(game,load=True);self.assertIsNone(self.resolve(game))
        self.assertEqual('graveyard',game.state.cards[victim.object_id].zone)
        self.assertEqual(2,game.state.cards[source.object_id].counters['+1/+1']);self.replay(game,load=True)

    def test_c286_new_opponent_permanent_after_resolution_keeps_defenses(self):
        game=self.session(930287);source=self.add(game.engine,'Shay Cormac')
        later=self.add(game.engine,'C286 Later Flash Witness',seat='B',zone='hand');self.assert_closed(game,source);self.assert_closed(game,later)
        self.prepare(game,mana={'C':1});game.state.players['B'].mana_pool['C']=1;self.checkpoint(game);self.priority(game,'A')
        ability,=[a for a in game.engine._activated_abilities(source) if a.cost_text=='{1}']
        self.assertTrue(game.act('pilot:A',{'action_id':f'activate:{source.ref}:{ability.ability_id}','pay':'auto'}).ok)
        self.assertIsNone(self.resolve(game));self.cast(game,'B',later);game=self.replay(game,load=True);self.assertIsNone(self.resolve(game))
        data=game.engine._effective_card_data(game.state.cards[later.object_id]);labels={str(k).casefold() for k in data.get('keywords',())}
        self.assertIn('hexproof',labels);self.assertIn('indestructible',labels)
        self.assertTrue(any(isinstance(f,WardSpec) for f in canonical_ability_fragments(data.get('ability_fragments',()))));self.replay(game,load=True)
