"""Native attached-damage actions, without TestCase ancestry."""
import scenario_protocol_fixture as scenario
import native_database_fixture as native_fixture
from pathlib import Path
import tempfile
from common import ROOT
import optional_result_followup_fixture as actions
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class AttachmentDamageFixture(actions.OptionalResultFollowupFixture):
    setUpClass = native_fixture.native_database_setup(
        filename='attachment-damage.sqlite3',
        sources=('bound-effect-program-cards.json', 'attachment-damage-cards.json'),
        deck_name='Attached damage',
        land='Generic Bound Plains',
    )

    def attach_cast(self, s, aura, body):
        self.cast(s, aura.controller, aura, [body.ref])
        self.settle(s)
        self.assertEqual(body.object_id, s.state.cards[aura.object_id].attached_to)

    def attack_for(self, s, seat, assignments):
        self.until(s, lambda s: s.state.pending_decision is not None and s.state.pending_decision.kind == 'combat.attackers')
        command = {'action_id': 'attack', 'attackers': {body.ref: recipient for body, recipient in assignments}}
        before = authoritative_state_hash(s.state)
        foreign = 'D' if seat != 'D' else 'C'
        self.assertFalse(s.act('pilot:' + foreign, command).ok)
        self.assertEqual(before, authoritative_state_hash(s.state))
        result = scenario.accepted_action(self, s.act, 'pilot:' + seat, command)

    def choose_as(self, s, seat, **fields):
        command = {'action_id': 'choose', **fields}
        before = authoritative_state_hash(s.state)
        foreign = 'D' if seat != 'D' else 'C'
        self.assertFalse(s.act('pilot:' + foreign, command).ok)
        self.assertEqual(before, authoritative_state_hash(s.state))
        result = scenario.accepted_action(self, s.act, 'pilot:' + seat, command)

    def damage_pending(self, s, source):
        self.until(s, lambda s: self.trigger_count(s, source) > 0)

    def ping(self, s, seat, source, target):
        self.activate(s, seat, source, [target])
