"""Combat source-power and individual own-turn subtype death witnesses."""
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

TEXT = ("At the beginning of combat on your turn, put a number of +1/+1 counters equal to Jenova's power "
        "on up to one other target creature. That creature becomes a Mutant in addition to its other types.\n"
        "Whenever a Mutant you control dies during your turn, you draw cards equal to its power.")

class CombatSourcePowerSubtypeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards = [row for row in base['cards'] if row['name'] in {'Generic Bound Commander','Generic Bound Plains'}]
        def row(i, name, kind, cost, cmc, text='', power=None, toughness=None):
            return {**base['cards'][0], 'oracle_id':f'00000000-0000-4000-8000-{921200+i:012d}', 'name':name,
                    'type_line':kind,'mana_cost':cost,'cmc':cmc,'oracle_text':text,'power':power,'toughness':toughness,
                    'colors':[],'color_identity':[],'keywords':[]}
        source = row(0,'Jenova, Ancient Calamity','Legendary Creature — Alien','{2}{B}{G}',4,TEXT,'1','5')
        source.update(oracle_id='9370f6bf-d6a0-4c5b-828f-7229f563cc07',colors=['B','G'],color_identity=['B','G'])
        cards.extend((source, row(1,'Four Power Mutant','Creature — Mutant','{1}',1,power='4',toughness='4'),
            row(2,'Ordinary Combat Target','Creature — Bear','{1}',1,power='2',toughness='2'),
            row(3,'Power Draw Removal','Instant','{B}',1,'Destroy target creature.'),
            row(4,'Ordinary Probe Swamp','Basic Land — Swamp','',0)))
        fixture = folder/'combat-subtype-power.json'
        fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf-8')
        database = folder/'combat-subtype-power.sqlite3'
        build_fixture_database([fixture],database)
        cls.db=CardDatabase(database); cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Combat and death power',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_original_source_has_two_independent_owned_events(self):
        source=self.db.lookup('Jenova, Ancient Calamity',fuzzy=False)
        options={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(source,**options)
        self.assertEqual('exact',ir.status,ir.material_residuals)
        self.assertEqual({'step.begin','creature.dies'}, {node.event for node in ir.faces[0].nodes})
        with patch('quorune.compiler.combat_source_power_subtype.native_combat_source_power_subtype_body',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(source,**options).status)
        with patch('quorune.compiler.owned_subtype_turn_death.native_owned_subtype_turn_death_draw',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(source,**options).status)

    def test_combat_may_target_opponent_and_uses_departed_source_power(self):
        game=self.session(921201)
        source=self.add(game.engine,'Jenova, Ancient Calamity')
        source.counters['+1/+1']=2
        target=self.add(game.engine,'Ordinary Combat Target',seat='B')
        removal=self.add(game.engine,'Power Draw Removal',seat='B',zone='hand')
        self.assert_closed(game,source); self.assert_closed(game,removal)
        self.add(game.engine, 'Ordinary Probe Swamp', seat='B')
        self.prepare(game)
        self.checkpoint(game)
        self.until(game,lambda s:s.state.step=='beginning_combat' and s.state.pending_decision is not None
                   and s.state.pending_decision.kind=='semantic.target')
        schema=game.packet('pilot:A',full=True)['decision']['ctx']['target_schema']
        group,=schema['groups']
        self.assertIn(target.ref,group['legal_refs']); self.assertNotIn(source.ref,group['legal_refs'])
        self.target(game,'A',[target.ref])
        self.cast(game,'B',removal,[source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(3,game.state.cards[target.object_id].counters.get('+1/+1'))
        self.assertIn('Mutant',game.engine._effective_card_data(game.state.cards[target.object_id])['type_line'])
        self.replay(game,load=True)

    def test_mutant_death_draws_event_power_only_on_controller_turn(self):
        for active in ('A','B'):
            with self.subTest(active=active):
                game=self.session(921202+(active=='B'))
                source=self.add(game.engine,'Jenova, Ancient Calamity')
                victim=self.add(game.engine,'Four Power Mutant')
                removal=self.add(game.engine,'Power Draw Removal',zone='hand')
                self.assert_closed(game,source); self.assert_closed(game,removal)
                self.prepare(game,active=active,mana={'B':1}); self.checkpoint(game)
                before=len(game.state.players['A'].zones['hand'])
                self.cast(game,'A',removal,[victim.ref])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(before-1+(4 if active=='A' else 0),len(game.state.players['A'].zones['hand']))
                self.replay(game,load=True)
