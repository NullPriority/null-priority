"""Native designation action fixture; deliberately not a TestCase."""
import native_database_fixture as native_fixture
from pathlib import Path
import tempfile
from common import ROOT
import optional_result_followup_fixture as actions
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class DesignationEventFixture(actions.OptionalResultFollowupFixture):
    setUpClass = native_fixture.native_database_setup(
        filename='designation-events.sqlite3',
        sources=('bound-effect-program-cards.json', 'designation-event-cards.json'),
        deck_name='Designation events',
        land='Generic Bound Plains',
    )

    def activate(self, s, seat, source, targets=(), *, reserve=None):
        self.priority(s, seat)
        current = s.state.cards[source.object_id]
        offered = next(a for a in s.packet('pilot:' + seat, full=True)['decision']['ctx']['legal']['actions']
                       if a['id'].startswith('activate:' + current.ref + ':'))
        r = s.act('pilot:' + seat, {'action_id': offered['id'], 'targets': list(targets),
                                  'pay': 'auto', 'reserve': reserve or {}})
        self.assertTrue(r.ok, r.summary)
