"""Join physical face owners to actual flip, stabilization and entry boundaries."""
from dataclasses import replace
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

import test_bound_effect_programs as bound
import test_permanent_composition as fixtures
from quorune.composition_characteristics import composition_copiable_values
from quorune.composition_storage import PermanentCompositionStorage
from quorune.day_night import _designation_after_casts
from quorune.permanent_composition import MergePosition
from quorune.permanent_transform import commit_source_flip, physical_entry_plan
from quorune.state_based_execution import prepare_state_based_pass


class FlipTests(unittest.TestCase):
    def setUp(self):
        root, base, incoming = fixtures.CompositionStorageTests().snapshots()
        self.root = root
        card = incoming.detached_card()
        card.oracle_id = "physical-flip"
        faces = ({"name": "Student", "type_line": "Creature", "keywords": ["Flying"]},
                 {"name": "Teacher", "type_line": "Legendary Creature", "keywords": ["Haste"]})
        incoming = replace(incoming, card_state=card.to_dict(), copiable_values=faces[0])
        root.permanent_composition = PermanentCompositionStorage.single(base).merge(
            incoming, position=MergePosition.BOTTOM, timestamp=7, expected_object=base.identity)
        records = {root.oracle_id: NS(layout="normal"), card.oracle_id: NS(layout="flip", faces=faces)}
        self.host = NS(state=NS(cards={root.object_id: root}), _log=Mock(),
                       card_db=NS(by_oracle_id=records.get),
                       _copyable_characteristics=Mock(side_effect=lambda view: faces[int(view.annotations["flipped"])]))
        self.intent = NS(actor="B", object_id=root.object_id, card_ref=root.ref,
                         incarnation=root.logical_object_id, reason="flip")
        for name in ("characteristic_read_frames.invalidate_characteristic_reads",
                     "soulbond_state.reconcile_soulbond_pairs"):
            self.enterContext(patch("quorune." + name))

    def test_buried_flip(self):
        root = self.root
        before = root.permanent_composition
        self.assertEqual(["Flying"], composition_copiable_values(before)["keywords"])
        self.assertEqual(root.ref, commit_source_flip(self.host, self.intent))
        after = PermanentCompositionStorage.from_dict(root.permanent_composition.to_dict())
        self.assertEqual(before.parts[0], after.parts[0])
        self.assertEqual("stack", after.parts[1].card_state["zone"])
        self.assertEqual(["Haste"], composition_copiable_values(after)["keywords"])
        self.assertIsNone(commit_source_flip(self.host, self.intent))
        self.host._log.assert_called_once()
        self.intent.incarnation = "PART@1"
        root.annotations.pop("flipped")
        self.assertIsNone(commit_source_flip(self.host, self.intent))
        self.host._copyable_characteristics.assert_called_once()

    def test_projection_failure(self):
        before = self.root.to_dict()
        self.host._copyable_characteristics.side_effect = ValueError("bad component")
        with self.assertRaisesRegex(ValueError, "bad component"):
            commit_source_flip(self.host, self.intent)
        self.assertEqual(before, self.root.to_dict())
        self.host._log.assert_not_called()


class BoundaryTests(unittest.TestCase):
    def test_previous_team(self):
        for current, counts, expected in (
            ("day", {}, "night"), ("day", {"B": 1}, "day"),
            ("night", {"A": 1, "B": 1}, "night"), ("night", {"B": 2}, "day"),
        ):
            self.assertEqual(expected, _designation_after_casts(
                current, previous_active_player="A", previous_active_players=("A", "B"),
                cast_counts={"C": 4, **counts}))

    def test_closure273_join_transform_BoundaryTests_entry(self):
        card = fixtures.CompositionSnapshotTests().card(zone="stack", face_down=False, active_face="Front")
        for line, expected in (("Instant", "graveyard"), ("Sorcery", "graveyard"), ("Creature", "battlefield")):
            record = NS(layout="modal_dfc", faces=({"name": "Front", "type_line": "Creature"},
                                                   {"name": "Back", "type_line": line}))
            host = NS(state=NS(day_night="day"), card_record=lambda _: record)
            self.assertEqual(expected, physical_entry_plan(host, card, "Back").destination)
            self.assertEqual(("stack", "Front"), (card.zone, card.active_face))


class BoundTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    setUpClass = classmethod(fixtures.CompositionCaptureNativeTests.setUpClass.__func__)
    tearDownClass = classmethod(fixtures.CompositionCaptureNativeTests.tearDownClass.__func__)

    def test_before_state_based_read(self):
        helper = bound.BoundEffectProgramRuntimeTests
        engine = helper.session(self, 959234).engine
        engine.state.day_night = "day"
        card = helper.add(self, engine, "Sunlit Adept // Moonlit Adept", ref="BOUND_CHECK")
        for designation, count in (("day", 0), ("night", 1), ("night", 1), ("day", 2)):
            engine.state.day_night = designation
            prepare_state_based_pass(engine)
            self.assertEqual(count, card.transform_count)
