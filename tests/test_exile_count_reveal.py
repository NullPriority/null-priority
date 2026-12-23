import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
import tempfile
import unittest
from pathlib import Path
from dataclasses import replace
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class ExileCountRevealTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.native_database_setup(
        filename='cards.sqlite3',
        sources=('bound-effect-program-cards.json', 'precons-wave5-cards.json'),
        deck_name='Reveal',
        commander='Generic Bound Commander',
        land='Generic Bound Plains',
    )

    def test_only_next_end_step(self):
        record = self.db.lookup('Synthetic Destiny',fuzzy=False)
        opts = dict(capability_registry=self.registry,capability_profile='commander_review')
        self.assertEqual('exact',compile_oracle_card(record,**opts).status)
        mutant = replace(record,oracle_text=record.oracle_text.replace('next end step','next upkeep'))
        self.assertNotEqual('exact',compile_oracle_card(mutant,**opts).status)

    def test_exile_then_reveal_and_replay(self):
        game = self.session(999741)
        spell = self.add(game.engine,'Synthetic Destiny',zone='hand')
        own = self.add(game.engine,'Generic Bound Body',zone='battlefield',ref='own')
        other = self.add(game.engine,'Generic Bound Body',seat='B',zone='battlefield',ref='other')
        lower = self.add(game.engine,'Generic Bound Body',zone='library',ref='lower')
        hit = self.add(game.engine,'Generic Bound Body',zone='library',ref='hit')
        miss = self.add(game.engine,'Generic Bound Plains',zone='library',ref='miss')
        scenario.prepare_checkpoint(self, game, spell, mana={'C':4,'U':2})
        self.priority(game,'A')
        command = {'action_id':'cast:'+spell.ref,'pay':'auto'}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:B',command).ok)
        self.assertEqual(before,authoritative_state_hash(game.state))
        self.assertTrue(game.act('pilot:A',command).ok)
        self.assertIsNone(self.resolve(game))
        self.assertEqual('exile',game.state.cards[own.object_id].zone)
        self.assertEqual('battlefield',game.state.cards[other.object_id].zone)
        self.assertEqual('library',game.state.cards[hit.object_id].zone)
        game = self.replay(game,load=True)
        self.until(game,lambda s:s.state.step=='end_step' and bool(s.state.stack))
        self.assertIsNone(self.resolve(game))
        self.assertEqual('battlefield',game.state.cards[hit.object_id].zone)
        for card in (lower,miss):
            self.assertEqual('library',game.state.cards[card.object_id].zone)
        self.assertEqual('exile',game.state.cards[own.object_id].zone)
        self.replay(game,load=True)
