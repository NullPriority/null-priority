"""Land sacrifice uses the current graveyard count and original source copy."""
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


class ScouringSwarmC8Tests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        cards.append({**base['cards'][0],'oracle_id':'00000000-0000-4000-8000-000000928255','name':'Land Sacrifice Witness',
            'type_line':'Artifact','mana_cost':'{1}','cmc':1,'oracle_text':'Sacrifice a land: Draw a card.',
            'power':None,'toughness':None,'colors':[],'color_identity':[],'keywords':[]})
        fixture=folder/'swarm.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]},ensure_ascii=False),encoding='utf8')
        db=folder/'swarm.sqlite3';build_fixture_database([fixture, ROOT/'tests/fixtures/edhrec-c08-original-cards.json'], db);cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Scouring Swarm',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_original_and_branch_native_mutation(self):
        record=self.db.lookup('Scouring Swarm',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.compiler.scouring_swarm_branches.native_scouring_swarm_body',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_sacrifice_checks_seven_after_move_and_replays_both_results(self):
        for previous in (5,6):
            with self.subTest(previous=previous):
                game=self.session(928255+previous);source=self.add(game.engine,'Scouring Swarm')
                feeder=self.add(game.engine,'Land Sacrifice Witness');land=self.add(game.engine,'Generic Bound Plains',ref='swarm-sacrificed-land')
                for i in range(previous):self.add(game.engine,'Generic Bound Plains',zone='graveyard',ref='swarm-grave-'+str(i))
                hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='swarm-private')
                self.assert_closed(game,source);self.assert_closed(game,feeder);self.prepare(game);self.checkpoint(game);self.priority(game,'A')
                action=next(a for a in game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if a['id'].startswith('activate:'+feeder.ref+':'))
                result=game.act('pilot:A',{'action_id':action['id'],'cost_cards':[land.ref],'pay':'auto'});self.assertTrue(result.ok,result.summary)
                game=self.replay(game,load=True);self.resolve_top(game)
                tokens=[c for c in game.state.cards.values() if c.is_token and c.zone=='battlefield' and c.controller=='A']
                self.assertEqual(1,len(tokens));self.assertTrue(tokens[0].tapped)
                self.assertEqual(previous==6,tokens[0].printed_name=='Scouring Swarm')
                self.assertIn('flying',game.engine._combat_keywords(tokens[0]))
                for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
                    self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
                self.assertIsNone(self.resolve(game));self.replay(game,load=True)
