"""Treasure creation precedes the live threshold and actual Saga sacrifice."""
import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.fixed_token_production import TREASURE_TOKEN_CHARACTERISTICS
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database

class MistyMountainsC10Tests(InheritedNativeFixture,unittest.TestCase):
    def test_native_treasure_reward_preserves_dragon_and_closed_node(self):
        from quorune.rules.saga_treasure_sacrifice import dragon, effects, node_capabilities, decode_intent, MECHANIC
        self.assertEqual('6', dragon()['characteristics']['power'])
        self.assertTrue(node_capabilities(effects=effects(), target_schema=None, mechanic_ids=(MECHANIC,)))
        self.assertFalse(node_capabilities(effects=effects(), target_schema={}, mechanic_ids=(MECHANIC,)))
        identity = {'actor': 'P', 'stack_ref': 'S', 'source_object_id': 'O', 'source_identity': 'L'}
        self.assertEqual(identity, decode_intent(identity))
        with self.assertRaises(ValueError):
            decode_intent(dict(identity, extra=True))
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        db=folder/'cards.sqlite3';build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/edhrec-c10-originals.json'],db);cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Treasure Saga',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_c281_original_and_native_saga_result_mutation(self):
        record=self.db.lookup('The Misty Mountains Cold',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.rules.saga_treasure_sacrifice.native_treasure_saga_result',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_c281_new_treasure_satisfies_threshold_before_sacrifice(self):
        for previous in (0,3):
            with self.subTest(previous=previous):
                game=self.session(930281+previous);source=self.add(game.engine,'The Misty Mountains Cold',zone='hand')
                if previous:game.engine.create_token('A',name='Treasure Token',characteristics=TREASURE_TOKEN_CHARACTERISTICS,quantity=previous)
                self.assert_closed(game,source);self.prepare(game,mana={'C':2,'R':1});self.checkpoint(game)
                self.cast(game,'A',source);game=self.replay(game,load=True);self.assertIsNone(self.resolve(game))
                treasures=[c for c in game.state.cards.values() if c.is_token and c.zone=='battlefield' and c.printed_name=='Treasure Token']
                dragons=[c for c in game.state.cards.values() if c.is_token and c.zone=='battlefield' and c.printed_name=='Dragon Token']
                self.assertEqual(previous+1,len(treasures));self.assertEqual(int(previous==3),len(dragons))
                self.assertEqual('graveyard' if previous==3 else 'battlefield',game.state.cards[source.object_id].zone)
                if dragons:
                    data=game.engine._effective_card_data(dragons[0]);self.assertEqual(('6','6'),(str(data['power']),str(data['toughness'])))
                    self.assertIn('Flying',data['keywords'])
                self.replay(game,load=True)

    def test_c281_removed_saga_cannot_be_sacrificed_or_create_dragon(self):
        game=self.session(930285);source=self.add(game.engine,'The Misty Mountains Cold',zone='hand')
        bounce=self.add(game.engine,'Disenchant',seat='B',zone='hand')
        game.engine.create_token('A',name='Treasure Token',characteristics=TREASURE_TOKEN_CHARACTERISTICS,quantity=3)
        self.assert_closed(game,source);self.assert_closed(game,bounce);self.prepare(game,mana={'C':2,'R':1})
        game.state.players['B'].mana_pool.update({'C':1,'W':1});self.checkpoint(game);self.cast(game,'A',source);self.resolve_top(game)
        self.cast(game,'B',bounce,[source.ref]);self.resolve_top(game);game=self.replay(game,load=True);self.assertIsNone(self.resolve(game))
        self.assertEqual('graveyard',game.state.cards[source.object_id].zone)
        self.assertFalse(any(c.is_token and c.zone=='battlefield' and c.printed_name=='Dragon Token' for c in game.state.cards.values()))
        self.replay(game,load=True)
