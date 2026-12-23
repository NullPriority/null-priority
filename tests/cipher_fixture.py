"""Original Cipher cards resolve, encode and cast independent combat copies."""
import native_database_fixture as native_fixture
from pathlib import Path
import tempfile
from common import ROOT
import optional_result_followup_fixture as fixtures
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class CipherFixture(fixtures.OptionalResultFollowupFixture):
    setUpClass = native_fixture.native_database_setup(
        filename='cipher.sqlite3',
        sources=('bound-effect-program-cards.json', 'cipher-cards.json'),
        deck_name='Cipher',
        land='Generic Bound Plains',
    )

    def choose_as(self, s, seat, **fields):
        action = fields.get('choice', 'choose') if s.state.pending_decision.kind == 'selection.exile_cast' else 'choose'
        command = {'action_id': action, **fields}
        before = authoritative_state_hash(s.state)
        wrong = 'D' if seat != 'D' else 'C'
        self.assertFalse(s.act('pilot:' + wrong, command).ok)
        self.assertEqual(before, authoritative_state_hash(s.state))
        result = s.act('pilot:' + seat, command)
        self.assertTrue(result.ok, result.summary)
