"""Kotis uses a distinct once-per-turn payment and grouped entry witness."""
import json
import tempfile
import unittest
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

TEXT = ("Once during each of your turns, you may cast a creature spell from your graveyard by exiling three other cards from your graveyard in addition to paying its other costs.\n"
        "Whenever one or more creatures you control enter, if one or more of them entered from a graveyard or was cast from a graveyard, put two +1/+1 counters on Kotis.")

class GraveyardThreeCastTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(); folder = Path(cls.temporary.name)
        base = json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards = [r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        source = {**base['cards'][0], 'oracle_id':'0177b410-b559-491f-b393-ac3ed774653c', 'name':'Kotis, Sibsig Champion',
            'type_line':'Legendary Creature — Zombie Warrior','mana_cost':'{B}{G}{U}','cmc':3,'oracle_text':TEXT,
            'power':'3','toughness':'3','colors':['B','G','U'],'color_identity':['B','G','U'],'keywords':[]}
        cards.append(source)
        fixture=folder/'kotis.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        db=folder/'kotis.sqlite3';build_fixture_database([fixture],db)
        cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Kotis permission',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_native_compiler_and_grouped_event_mutations_fail_closed(self):
        record=self.db.lookup('Kotis, Sibsig Champion',fuzzy=False)
        opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.rules.graveyard_three_cast.native_graveyard_cast_three_others',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)
        with patch('quorune.compiler.graveyard_entry_counters.native_graveyard_creature_entry_counter',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_other_cards_paid_once_and_qualified_entry_replay(self):
        game=self.session(925237);source=self.add(game.engine,'Kotis, Sibsig Champion')
        creature=self.add(game.engine,'Generic Bound Body',zone='graveyard',ref='graveyard-creature')
        extra=[self.add(game.engine,'Generic Bound Plains',zone='graveyard',ref='price-'+str(i)) for i in range(6)]
        second=self.add(game.engine,'Generic Bound Body',zone='graveyard',ref='second-graveyard-creature')
        hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='kotis-private')
        self.assert_closed(game,source);self.prepare(game,mana={'C':8,'W':2});self.checkpoint(game)
        self.priority(game,'A');actions=game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        cast=next(a for a in actions if a['id']=='cast:'+creature.ref)
        option=next(o for o in cast['cost_options'] if o.get('permission_source'))
        before=authoritative_state_hash(game.state)
        command={'action_id':'cast:'+creature.ref,'cost_option':option['id'],'pay':'auto',
                 'kotis_exile_cards':[creature.ref,extra[0].ref,extra[1].ref]}
        self.assertFalse(game.act('pilot:A',command).ok);self.assertEqual(before,authoritative_state_hash(game.state))
        command['kotis_exile_cards']=[c.ref for c in extra[:3]]
        self.assertFalse(game.act('pilot:B',command).ok);self.assertEqual(before,authoritative_state_hash(game.state))
        self.assertTrue(game.act('pilot:A',command).ok)
        self.assertEqual(['exile']*3,[game.state.cards[c.object_id].zone for c in extra[:3]])
        game=self.replay(game,load=True);self.assertIsNone(self.resolve(game))
        self.assertEqual('battlefield',game.state.cards[creature.object_id].zone)
        self.assertEqual(2,game.state.cards[source.object_id].counters['+1/+1'])
        self.priority(game,'A');actions=game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        row=next((a for a in actions if a['id']=='cast:'+second.ref),None)
        self.assertTrue(row is None or not any(o.get('permission_source') for o in row.get('cost_options',())))
        for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
            self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
        self.replay(game,load=True)

    def test_native_cost_matching_requires_disjoint_physical_cards(self):
        from _quorune_rules_native import native_distinct_cost_groups
        self.assertTrue(native_distinct_cost_groups([(2,['a','b','c']),(1,['a'])]))
        self.assertFalse(native_distinct_cost_groups([(3,['a','b','c']),(1,['a'])]))
        self.assertFalse(native_distinct_cost_groups([(2,['a','a'])]))
