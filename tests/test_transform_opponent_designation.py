"""The native transform proposal chooses an opponent before either face commits."""

from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from attachment_damage_fixture import AttachmentDamageFixture
from common import ROOT
from quorune.carddb import CardDatabase
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.transform_opponent_designation import ANNOTATION, CAPABILITY, EVENT, current_transform_opponent
from quorune.transform_order_model import TransformTimestampContinuation, TransformTimestampModelError
from scripts.build_test_database import build_fixture_database


class TransformOpponentDesignationTests(AttachmentDamageFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / 'transform-opponent-designation.sqlite3'
        build_fixture_database([
            ROOT / 'tests/fixtures/bound-effect-program-cards.json',
            ROOT / 'tests/fixtures/transform-opponent-designation-cards.json',
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Transform designation witness', [
            DeckEntry('Isamaru, Hound of Konda', 1, 'commander'),
            DeckEntry('Generic Bound Plains', 30),
        ], ['Isamaru, Hound of Konda'])

    def fixture(self, game, *, seat='A', zone='battlefield', ref=None):
        card = self.add(game.engine, 'Trial Envoy // Trial Rival', seat=seat, zone=zone, ref=ref)
        if zone == 'battlefield':
            card.active_face = 'Trial Envoy'
        return card

    def chosen(self, game, source):
        return current_transform_opponent(game.state.cards[source.object_id])

    def unchanged(self, game, source):
        card = game.state.cards[source.object_id]
        self.assertEqual(0, card.transform_count)
        self.assertNotIn(ANNOTATION, card.annotations)

    def choose(self, game, actor, opponent):
        pending = game.state.pending_decision
        self.assertEqual(('permanent.transform_opponent', [actor]), (pending.kind, pending.actors))
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:D', {'action_id': 'choose', 'choice': opponent}).ok)
        self.assertFalse(game.act(f'pilot:{actor}', {'action_id': 'choose', 'choice': actor}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act(f'pilot:{actor}', {'action_id': 'choose', 'choice': opponent})
        self.assertTrue(result.ok, result.summary)

    def test_native_moonmist_preflights_all_controllers_then_keeps_timestamp_order(self):
        game = self.session(1431001)
        first = self.fixture(game, ref='a-transform-one')
        second = self.fixture(game, ref='a-transform-two')
        other = self.fixture(game, seat='B', ref='b-transform-one')
        moonmist = self.add(game.engine, 'Moonmist', zone='hand')
        original_ids = {card.object_id: card.logical_object_id for card in (first, second, other)}
        self.ready(game, {'C': 1, 'G': 1})
        self.assert_closed(game, first)
        self.assert_closed(game, moonmist)
        self.cast(game, 'A', moonmist)
        self.assertEqual('permanent.transform_opponent', self.resolve(game).kind)
        game = self.replay(game, load=True)
        for card, actor, opponent in ((first, 'A', 'B'), (second, 'A', 'C'), (other, 'B', 'A')):
            for unchanged in (first, second, other):
                self.unchanged(game, unchanged)
            payload = game.packet(f'pilot:{actor}', full=True)['decision']['ctx']
            self.assertEqual(card.ref, payload['card'])
            self.choose(game, actor, opponent)
        self.assertEqual('permanent.timestamp_order', game.state.pending_decision.kind)
        for card in (first, second, other):
            self.unchanged(game, card)
        self.assertEqual(3, len(game.packet('pilot:A', full=True)['decision']['ctx']['previous_opponents']))
        game = self.replay(game, load=True)
        result = game.act('pilot:A', {'action_id': 'order', 'cards': [second.ref, first.ref]})
        self.assertTrue(result.ok, result.summary)
        self.settle(game)
        self.assertEqual(('B', 'C', 'A'), tuple(self.chosen(game, card) for card in (first, second, other)))
        self.assertLess(game.state.cards[second.object_id].zone_timestamp, game.state.cards[first.object_id].zone_timestamp)
        for card in (first, second, other):
            current = game.state.cards[card.object_id]
            self.assertEqual(('Trial Rival', 1, original_ids[card.object_id]),
                             (current.active_face, current.transform_count, current.logical_object_id))
        self.private(game)
        self.replay(game, load=True)

    def test_paid_ordinary_transform_uses_current_controller_and_keeps_the_choice_after_transfer(self):
        game = self.session(1431002)
        source = self.fixture(game, seat='B')
        temporary_control = self.add(game.engine, 'Act of Treason', zone='hand')
        original = source.logical_object_id
        self.ready(game, {'C': 3, 'R': 1})
        self.assert_closed(game, source)
        self.cast(game, 'A', temporary_control, [source.ref])
        self.settle(game)
        self.assertEqual('A', game.state.cards[source.object_id].controller)
        self.activate(game, 'A', source)
        self.assertEqual('permanent.transform_opponent', self.resolve(game).kind)
        self.unchanged(game, source)
        game = self.replay(game, load=True)
        self.choose(game, 'A', 'C')
        self.settle(game)
        self.assertEqual('C', self.chosen(game, source))
        self.finish_turn(game)
        current = game.state.cards[source.object_id]
        self.assertEqual(('B', 'Trial Rival', original, 1),
                         (current.controller, current.active_face, current.logical_object_id, current.transform_count))
        self.assertEqual('C', self.chosen(game, source))
        self.replay(game, load=True)

    def test_cast_and_entry_with_the_back_face_up_do_not_choose_an_opponent(self):
        game = self.session(1431003)
        source = self.fixture(game, zone='graveyard')
        self.ready(game, {'C': 1, 'G': 1})
        self.assert_closed(game, source)
        result = game.act('pilot:A', {'action_id': f'cast:{source.ref}:face:Trial Rival', 'face': 'Trial Rival',
                                     'cost_option': 'disturb', 'targets': [], 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)
        game = self.replay(game, load=True)
        self.settle(game)
        current = game.state.cards[source.object_id]
        self.assertEqual(('battlefield', 'Trial Rival'), (current.zone, current.active_face))
        self.unchanged(game, source)
        self.assertIsNone(self.chosen(game, source))
        self.replay(game, load=True)

    def test_exact_face_descriptor_and_original_continuation_codec(self):
        record = self.db.lookup('Trial Envoy // Trial Rival', fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile='commander_review')
        self.assertEqual('exact', ir.status, ir.material_residuals)
        nodes = [node for face in ir.faces for node in face.nodes if node.event == EVENT]
        self.assertEqual(1, len(nodes))
        self.assertIn(CAPABILITY, nodes[0].capability_dependencies)
        game = self.session(1431004)
        source = self.fixture(game)
        self.ready(game, {'C': 1})
        self.activate(game, 'A', source)
        self.assertEqual('permanent.transform_opponent', self.resolve(game).kind)
        raw = game.state.pending_decision.continuation['transform_timestamp_order']
        self.assertEqual(3, raw['schema_version'])
        frame = TransformTimestampContinuation.from_dict(raw)
        self.assertEqual(raw, frame.to_dict())
        with self.assertRaises(TransformTimestampModelError):
            TransformTimestampContinuation.from_dict({**raw, 'schema_version': 2})
        choice, = frame.request.opponent_choices
        stale = replace(choice, identity=ContinuousObjectIdentity(source.object_id, source.object_id + '@99'))
        request = replace(frame.request, opponent_choices=(stale,))
        with self.assertRaises(TransformTimestampModelError):
            request.validate_current(game.engine)
