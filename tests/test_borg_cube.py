"""Linked Borg assimilation keeps original exile and entry identities."""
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

TEXT=("Affinity for artifact creatures\nWhenever this Spacecraft enters or attacks, assimilate a creature card exiled with it. If you can't, exile up to one target creature. "
      "(To assimilate a card, put it onto the battlefield under your control with a +1/+1 counter. It's a Borg artifact creature and loses all other creature types.)\n"
      "Station\n12+ | Artifact creatures you control have flying.")

class BorgCubeTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        cards.append({**base['cards'][0],'oracle_id':'a59b854c-0e04-4581-b9d3-1516263d7ace','name':'Borg Cube',
            'type_line':'Artifact — Spacecraft','mana_cost':'{5}{W}{B}','cmc':7,'oracle_text':TEXT,
            'power':'6','toughness':'6','colors':['B','W'],'color_identity':['B','W'],'keywords':['Assimilate','Affinity','Station']})
        cards.append({**base['cards'][0],'oracle_id':'00000000-0000-4000-8000-000000925239','name':'Model Myr',
            'type_line':'Artifact Creature — Myr','mana_cost':'{1}','cmc':1,'oracle_text':'','power':'2','toughness':'2',
            'colors':[],'color_identity':[],'keywords':[]})
        fixture=folder/'borg.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        db=folder/'borg.sqlite3';build_fixture_database([fixture],db);cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Borg Cube',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_original_ability_and_source_scoped_borg_entry_grammar(self):
        record=self.db.lookup('Borg Cube',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.compiler.borg_assimilation.native_borg_assimilation_line',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)
        from quorune.creature_subtypes import canonical_creature_subtype
        self.assertEqual('borg', canonical_creature_subtype('Borg'))
        self.assertIsNone(canonical_creature_subtype('Borg Cube'))

    def test_exile_then_assimilate_original_card_with_live_entry_type_and_replay(self):
        game=self.session(925239);source=self.add(game.engine,'Borg Cube',zone='hand')
        victim=self.add(game.engine,'Model Myr',seat='B');other=self.add(game.engine,'Generic Bound Body',seat='C')
        hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='borg-private')
        self.assert_closed(game,source);self.prepare(game,mana={'C':5,'W':1,'B':1});self.checkpoint(game)
        self.cast(game,'A',source);self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.target')
        before=authoritative_state_hash(game.state);self.assertFalse(game.act('pilot:D',{'action_id':'choose','targets':[victim.ref]}).ok)
        self.assertEqual(before,authoritative_state_hash(game.state));self.target(game,'A',[victim.ref]);self.assertIsNone(self.resolve(game))
        self.assertEqual('exile',game.state.cards[victim.object_id].zone);game=self.replay(game,load=True)
        source=game.state.cards[source.object_id];source.counters['charge']=12;source.acquired_control_turn_count=-1
        self.checkpoint(game);self.attack(game,[(source,'B')]);self.target(game,'A',[])
        self.assertIsNone(self.resolve(game));result=game.state.cards[victim.object_id]
        self.assertEqual(('battlefield','A',1),(result.zone,result.controller,result.counters.get('+1/+1')))
        types,subtypes,_=game.engine._type_parts(game.engine._effective_card_data(result)['type_line'])
        self.assertTrue({'artifact','creature'}<=types);self.assertIn('borg',subtypes);self.assertNotIn('myr',subtypes)
        self.assertIn('flying',game.engine._combat_keywords(result));self.assertEqual('battlefield',game.state.cards[other.object_id].zone)
        for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
            self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
        self.replay(game,load=True)

    def test_source_scoped_type_form_preserves_noncreature_subtypes(self):
        from quorune.rules.borg_entry_setting import characteristics
        row=characteristics({'type_line':'Legendary Artifact Creature — Vehicle Myr','power':'2'})
        self.assertIn('Vehicle',row['type_line']);self.assertIn('Borg',row['type_line']);self.assertNotIn('Myr',row['type_line'])
        self.assertEqual('2',row['power'])
