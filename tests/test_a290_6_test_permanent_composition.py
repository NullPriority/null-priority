import unittest
from quorune.continuous_effect_model import ContinuousObjectIdentity as Identity
from quorune.permanent_composition import MergePosition
import test_permanent_composition as _fixtures
from native_database_fixture import native_database_teardown


class CompositionCaptureNativeTests(unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls):
        import tempfile
        from pathlib import Path
        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database
        cls.temp = tempfile.TemporaryDirectory()
        path = Path(cls.temp.name) / 'composition-capture.sqlite3'
        build_fixture_database([ROOT / 'tests/fixtures/bound-effect-program-cards.json', ROOT / 'tests/fixtures/plural-reanimation-cards.json', ROOT / 'tests/fixtures/typed-grant-carrier-cards.json', ROOT / 'tests/fixtures/banding-cards.json', ROOT / 'tests/fixtures/fixed-public-state-characteristics-cards.json', ROOT / 'tests/fixtures/fixed-basic-type-setting-cards.json', ROOT / 'tests/fixtures/activated-self-transform-cards.json', ROOT / 'tests/fixtures/morph-rules-cards.json', ROOT / 'tests/fixtures/face-down-method-cards.json', ROOT / 'tests/fixtures/nonmana-morph-cards.json', ROOT / 'tests/fixtures/composed-manifest-cards.json', ROOT / 'tests/fixtures/face-up-effect-cards.json', ROOT / 'tests/fixtures/double-faced-spell-copy-cards.json', ROOT / 'tests/fixtures/spell-history-transformations-cards.json', ROOT / 'tests/fixtures/conditional-copy-value-cards.json', ROOT / 'tests/fixtures/state-based-destination-cards.json'], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Composition capture', [DeckEntry('Generic Bound Commander', 1, 'commander'), DeckEntry('Generic Bound Plains', 30)], ['Generic Bound Commander'])

    tearDownClass = native_database_teardown(temporary_attribute='temp')

    def physical_face_fixture(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        from quorune.rules.composition_merge import prepare_composition_merge
        from quorune.zone_transitions import ZoneTransitionOwner
        session = H.session(self, 959230)
        engine = session.engine
        root = H.add(self, engine, 'Ornithopter', ref='FACE_ROOT')
        root.acquired_control_turn_count = -1
        root.counters = {'charge': 3}
        root.marked_damage = 1
        gargoyle = None
        for name, ref, mana in (('Thraben Gargoyle // Stonewing Antagonizer', 'FACE_GARGOYLE', {'C': 1}), ('Ulvenwald Captive // Ulvenwald Abomination', 'FACE_CAPTIVE', {'G': 2})):
            incoming = H.add(self, engine, name, zone='hand', ref=ref)
            if gargoyle is None:
                gargoyle = incoming
            action = H.ready(self, session, incoming, mana)
            self.assertTrue(session.act('pilot:A', {'action_id': action['id'], 'pay': 'auto'}).ok)
            root = engine.state.cards[root.object_id]
            reference = next((item.ref for item in engine.state.stack if item.card_object_id == incoming.object_id))
            ZoneTransitionOwner(engine).commit_composition_merge(prepare_composition_merge(engine, target=Identity(root.object_id, root.logical_object_id), source=Identity(incoming.object_id, incoming.logical_object_id), stack_ref=reference, position=MergePosition.BOTTOM))
        return (session, engine.state.cards[root.object_id], gargoyle)

    def manifested_composition_fixture(self, *, manifested_name='Viashino Firstblade', position=MergePosition.BOTTOM):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        from quorune.rules.composition_merge import prepare_composition_merge
        from quorune.zone_transitions import ZoneTransitionOwner
        session = H.session(self, 959241)
        engine = session.engine
        spell = H.add(self, engine, 'Soul Summons', zone='hand', ref='COMPOSED_MANIFEST_SOURCE')
        root = H.add(self, engine, manifested_name, zone='library', ref='COMPOSED_MANIFESTED')
        library = engine.state.players['A'].zones['library']
        library.remove(root.object_id)
        library.append(root.object_id)
        offer = H.ready(self, session, spell, {'C': 1, 'W': 1})
        H.checkpoint(self, session)
        self.assertTrue(session.act('pilot:A', {'action_id': offer['id'], 'pay': 'auto'}).ok)
        self.assertIsNone(H.resolve(self, session))
        root = engine.state.cards[root.object_id]
        other = H.add(self, engine, 'Ornithopter', zone='hand', ref='COMPOSED_MANIFEST_BURIED')
        offer = H.ready(self, session, other, {'C': 0})
        self.assertTrue(session.act('pilot:A', {'action_id': offer['id'], 'pay': 'auto'}).ok)
        stack_ref = next((item.ref for item in engine.state.stack if item.card_object_id == other.object_id))
        ZoneTransitionOwner(engine).commit_composition_merge(prepare_composition_merge(engine, target=Identity(root.object_id, root.logical_object_id), source=Identity(other.object_id, other.logical_object_id), stack_ref=stack_ref, position=position))
        return (session, engine.state.cards[root.object_id])

    def test_buried_double_faces_veto_face_down_without_clock_or_value_changes(self):
        from quorune.record import authoritative_state_hash
        from quorune.zone_transitions import ZoneTransitionOwner
        session, root, _ = self.physical_face_fixture()
        engine = session.engine
        before = authoritative_state_hash(engine.state)
        values = engine._copyable_characteristics(root)
        for _ in range(2):
            self.assertFalse(ZoneTransitionOwner(engine).turn_face_down(root))
            self.assertEqual(values, engine._copyable_characteristics(root))
            self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_mixed_merge_uses_top_without_turning_up_or_publishing_hidden_parts(self):
        from quorune.card_inspection_projection import _public_components
        for position in (MergePosition.TOP, MergePosition.BOTTOM):
            with self.subTest(position=position):
                session, root = self.manifested_composition_fixture(position=position)
                hidden_first = position == MergePosition.BOTTOM
                parts = root.permanent_composition.parts
                self.assertEqual([hidden_first, not hidden_first], [part.card_state['face_down'] for part in parts])
                self.assertIs(root.face_down, hidden_first)
                self.assertEqual([], _public_components(root))
                self.assertFalse(any((event.code == 'permanent.turn_face_up' for event in session.engine.state.events)))
                self.assertEqual([], session.engine.state.stack)

    def test_mixed_face_down_rolls_back_after_write_then_preserves_hidden_part(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.composition_storage import PermanentCompositionStorage
        from quorune.errors import GameRuleError, StateInvariantError
        from quorune.record import authoritative_state_hash
        from quorune.zone_transitions import ZoneTransitionOwner
        session, root = self.manifested_composition_fixture(position=MergePosition.TOP)
        engine = session.engine
        owner = ZoneTransitionOwner(engine)
        original = PermanentCompositionStorage.validate_carrier
        before = authoritative_state_hash(engine.state)
        hidden = root.permanent_composition.parts[1]
        clock = engine.state.timestamp_sequence
        with self.assertRaises(GameRuleError):
            owner.turn_face_down(replace(root))

        def fail_after_write(storage, card):
            original(storage, card)
            if card.face_down:
                raise StateInvariantError('Injected face-down carrier failure')
        with patch.object(PermanentCompositionStorage, 'validate_carrier', new=fail_after_write):
            with self.assertRaisesRegex(StateInvariantError, 'Injected face-down'):
                owner.turn_face_down(root)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        current = engine.state.cards[root.object_id]
        self.assertTrue(owner.turn_face_down(current))
        self.assertEqual(hidden, current.permanent_composition.parts[1])
        self.assertTrue(all((part.card_state['face_down'] for part in current.permanent_composition.parts)))
        self.assertEqual(clock + 1, engine.state.timestamp_sequence)
        after = authoritative_state_hash(engine.state)
        self.assertFalse(owner.turn_face_down(current))
        self.assertEqual(after, authoritative_state_hash(engine.state))

class CompositionStorageTests(unittest.TestCase):

    def snapshots(self):
        from quorune.composition_snapshot import CompositionObjectSnapshot
        root = _fixtures.CompositionSnapshotTests().card(face_down=False, active_face=None)
        source = _fixtures.CompositionSnapshotTests().card(object_id='INCOMING', ref='INCOMING_REF', zone='stack', zone_change_counter=1, controller='A', face_down=False, active_face=None)
        values = {'name': 'Part', 'type_line': 'Creature — Beast', 'power': '2', 'toughness': '6'}
        return (root, CompositionObjectSnapshot.capture(root, copiable_values=values, controller='B'), CompositionObjectSnapshot.capture(source, copiable_values=values, controller='C', stack_ref='SPELL', stack_kind='spell'))

    def test_face_down_checks_every_physical_layout_before_changing_any_component(self):
        from contextlib import nullcontext
        from dataclasses import replace
        from types import SimpleNamespace
        from quorune.composition_face_changes import commit_face_down_status
        from quorune.composition_storage import PermanentCompositionStorage
        from quorune.errors import GameRuleError
        root, base, incoming = self.snapshots()
        buried = incoming.detached_card()
        buried.oracle_id = 'buried'
        buried.annotations['copy_overrides'] = {'type_line': 'Creature'}
        incoming = replace(incoming, card_state=buried.to_dict())
        storage = PermanentCompositionStorage.single(base).merge(incoming, position=MergePosition.BOTTOM, timestamp=7, expected_object=base.identity)
        root.permanent_composition = storage
        before = root.to_dict()
        records = {root.oracle_id: SimpleNamespace(layout='normal')}
        state = SimpleNamespace(cards={root.object_id: root}, timestamp_sequence=7)
        reads = []

        def copy_values(card):
            reads.append(card.ref)
            return {'name': '', 'type_line': 'Creature', 'power': '2', 'toughness': '2'}
        host = SimpleNamespace(card_db=SimpleNamespace(by_oracle_id=records.get), transaction=nullcontext, _copyable_characteristics=copy_values)
        owner = SimpleNamespace(host=host, state=state)
        root.face_down = True
        with self.assertRaisesRegex(GameRuleError, 'top component'):
            commit_face_down_status(owner, root)
        self.assertTrue(root.face_down)
        root.face_down = False
        with self.assertRaisesRegex(GameRuleError, 'pinned database'):
            commit_face_down_status(owner, root)
        self.assertEqual(before, root.to_dict())
        for layout in ('transform', 'modal_dfc'):
            records['buried'] = SimpleNamespace(layout=layout)
            self.assertFalse(commit_face_down_status(owner, root))
            self.assertEqual(before, root.to_dict())
            self.assertEqual([], reads)
        records['buried'] = SimpleNamespace(layout='normal')
        self.assertTrue(commit_face_down_status(owner, root))
        self.assertEqual([root.ref, buried.ref], reads)
        self.assertTrue(root.face_down)
        self.assertTrue(all((part.card_state['face_down'] for part in root.permanent_composition.parts)))
        self.assertFalse(commit_face_down_status(owner, root))
        self.assertEqual([root.ref, buried.ref], reads)
        self.assertEqual(storage.topology, root.permanent_composition.topology)

class CompositionCharacteristicTests(unittest.TestCase):

    def test_buried_flip_without_retained_status_rejects_face_up_before_copy_reads(self):
        from dataclasses import replace
        from types import SimpleNamespace
        from quorune.characteristic_evaluation import type_parts
        from quorune.composition_storage import PermanentCompositionStorage
        from quorune.rules.composition_faces import prepare_composition_face_up
        from quorune.rules.copied_flip_faces import FLIPPED_STATUS
        root, base, incoming = CompositionStorageTests().snapshots()
        root.face_down = True
        root.annotations[FLIPPED_STATUS] = 'yes'
        base = replace(base, card_state=root.to_dict())
        buried = incoming.detached_card()
        buried.oracle_id = 'physical-flip'
        incoming = replace(incoming, card_state=buried.to_dict())
        root.permanent_composition = PermanentCompositionStorage.single(base).merge(incoming, position=MergePosition.BOTTOM, timestamp=7, expected_object=base.identity)
        records = {
            root.oracle_id: SimpleNamespace(layout='normal', type_line='Creature'),
            buried.oracle_id: SimpleNamespace(
                layout='flip', type_line='Creature',
                faces=({'name': 'NormalHalf', 'type_line': 'Creature'}, {'name': 'FlippedHalf', 'type_line': 'Creature'}),
            ),
        }
        host = SimpleNamespace(
            state=SimpleNamespace(cards={root.object_id: root}), seats=tuple('ABC'),
            card_db=SimpleNamespace(by_oracle_id=records.get), _type_parts=type_parts,
            _copyable_characteristics=lambda card: {'name': card.printed_name, 'type_line': 'Creature'},
        )
        before = root.to_dict()
        with self.assertRaisesRegex(ValueError, 'retained flipped status'):
            prepare_composition_face_up(host, base.identity)
        self.assertEqual(before, root.to_dict())
        root.annotations.pop(FLIPPED_STATUS)
        root.permanent_composition = None
        base = replace(base, card_state=root.to_dict())
        root.permanent_composition = PermanentCompositionStorage.single(base).merge(incoming, position=MergePosition.BOTTOM, timestamp=7, expected_object=base.identity)
        prepared = prepare_composition_face_up(host, base.identity)
        self.assertTrue(prepared.can_turn_face_up)
        self.assertFalse(prepared.after.parts[0].card_state['face_down'])
        self.assertIsNone(prepared.after.parts[1].card_state['active_face'])

    def test_face_down_preserves_copied_spell_token_creation_authority(self):
        from dataclasses import replace
        from types import SimpleNamespace
        from quorune.composition_face_changes import commit_face_down_status
        from quorune.composition_storage import PermanentCompositionStorage
        from quorune.defined_token_faces import DEFINED_TOKEN_IDENTITY_FIELD, incubator_definition
        from quorune.errors import GameRuleError
        root, base, incoming = CompositionStorageTests().snapshots()
        records = {root.oracle_id: SimpleNamespace(layout='normal'), 'copied-dfc': SimpleNamespace(layout='transform', faces=({}, {}))}
        state = SimpleNamespace(cards={root.object_id: root}, timestamp_sequence=7)
        host = SimpleNamespace(card_db=SimpleNamespace(by_oracle_id=records.get))
        owner = SimpleNamespace(host=host, state=state)
        for represented in (False, True):
            annotations = {}
            if represented:
                annotations[DEFINED_TOKEN_IDENTITY_FIELD] = incubator_definition().to_dict()
            raw = dict(incoming.card_state, object_kind='spell_copy', is_token=False, oracle_id='copied-dfc', active_face='Incubator', annotations=annotations)
            captured = replace(incoming, card_state=raw, stack_kind='spell_copy')
            root.permanent_composition = PermanentCompositionStorage.single(base).merge(captured, position=MergePosition.BOTTOM, timestamp=7, expected_object=base.identity)
            before = root.to_dict()
            if represented:
                self.assertFalse(commit_face_down_status(owner, root))
            else:
                with self.assertRaisesRegex(GameRuleError, 'explicit physical token definition'):
                    commit_face_down_status(owner, root)
            self.assertEqual(before, root.to_dict())
            self.assertEqual(7, state.timestamp_sequence)
