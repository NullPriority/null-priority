"""Individual death-or-exile triggers retain departure controller and power."""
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

TEXT=('Vigilance, menace\nWhenever another creature you control dies or is put into exile, put a +1/+1 counter on Syr Vondam and you gain 1 life.\n'
      'When Syr Vondam dies or is put into exile while its power is 4 or greater, destroy up to one target nonland permanent.')

class DeathOrExileTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        def row(i,name,kind,cost,cmc,text='',power=None,toughness=None):
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{924000+i:012d}',
                'name':name,'type_line':kind,'mana_cost':cost,'cmc':cmc,'oracle_text':text,'power':power,
                'toughness':toughness,'colors':[],'color_identity':[],'keywords':[]}
        source=row(0,'Syr Vondam, Sunstar Exemplar','Legendary Creature — Human Knight','{W}{B}',2,TEXT,'2','2')
        source.update(oracle_id='9e597063-c077-4236-a9e4-b0721b24677f',colors=['B','W'],color_identity=['B','W'],keywords=['Vigilance','Menace'])
        cards.extend((source,row(1,'Departure Destroy','Instant','{1}',1,'Destroy target creature.'),
            row(2,'Departure Exile','Instant','{1}',1,'Exile target creature.'),row(3,'Departure Artifact','Artifact','{1}',1)))
        fixture=folder/'death-exile.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        database=folder/'death-exile.sqlite3';build_fixture_database([fixture],database)
        cls.db=CardDatabase(database);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Death or exile',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_original_two_departure_abilities_are_separate(self):
        record=self.db.lookup('Syr Vondam, Sunstar Exemplar',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.compiler.death_or_exile.native_other_creature_death_or_exile',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)
        with patch('quorune.compiler.death_or_exile.native_self_power_death_or_exile',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_other_controlled_creature_death_and_exile_each_trigger_once(self):
        for exile in (False,True):
            with self.subTest(exile=exile):
                game=self.session(924001+exile);source=self.add(game.engine,'Syr Vondam, Sunstar Exemplar')
                victim=self.add(game.engine,'Generic Bound Body');removal=self.add(game.engine,'Departure Exile' if exile else 'Departure Destroy',zone='hand')
                hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='departure-private')
                self.assert_closed(game,source);self.assert_closed(game,removal);self.prepare(game,mana={'C':1});self.checkpoint(game)
                life=game.state.players['A'].life;self.cast(game,'A',removal,[victim.ref]);self.assertIsNone(self.resolve(game))
                self.assertEqual('exile' if exile else 'graveyard',game.state.cards[victim.object_id].zone)
                self.assertEqual(1,game.state.cards[source.object_id].counters['+1/+1']);self.assertEqual(life+1,game.state.players['A'].life)
                for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
                    self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
                self.replay(game,load=True)

    def test_source_departure_power_four_announces_optional_nonland_target(self):
        game=self.session(924003);source=self.add(game.engine,'Syr Vondam, Sunstar Exemplar');source.counters['+1/+1']=2
        target=self.add(game.engine,'Departure Artifact',seat='B');land=self.add(game.engine,'Generic Bound Plains',seat='C')
        removal=self.add(game.engine,'Departure Exile',zone='hand');self.assert_closed(game,source);self.assert_closed(game,removal)
        self.prepare(game,mana={'C':1});self.checkpoint(game);self.cast(game,'A',removal,[source.ref])
        self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.target')
        schema=game.packet('pilot:A',full=True)['decision']['ctx']['target_schema'];group,=schema['groups']
        self.assertIn(target.ref,group['legal_refs']);self.assertNotIn(land.ref,group['legal_refs'])
        game=self.replay(game,load=True);self.target(game,'A',[target.ref]);self.assertIsNone(self.resolve(game))
        self.assertEqual('exile',game.state.cards[source.object_id].zone);self.assertEqual('graveyard',game.state.cards[target.object_id].zone)
        self.replay(game,load=True)
