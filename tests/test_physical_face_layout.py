import unittest
from types import SimpleNamespace

import test_activated_self_transform as fixtures
from quorune.rules.composition_faces import physical_card_transform_faces


class PhysicalFaceTests(unittest.TestCase):
    session = fixtures.ActivatedTransformRuntimeTests.session
    add = fixtures.ActivatedTransformRuntimeTests.add

    @classmethod
    def setUpClass(cls):
        fixtures.ActivatedTransformRuntimeTests.setUpClass.__func__(cls)
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.addClassCleanup(cls.db.close)

    def test_temporary_set_snapshots_only_the_current_creature_face(self):
        from quorune.rules.temporary_self_copy import TemporaryPermanentCopySet

        game = self.session(7070801)
        engine = game.engine
        model = self.add(engine, "Autumnal Gloom // Ancient of the Equinox", seat="B", ref="model")
        body = self.add(engine, "Generic Bound Body", seat="C", ref="recipient")
        scope = TemporaryPermanentCopySet.ALL_OTHER_CREATURES
        effect = {**scope.to_effect(), "target": model.ref}
        engine.apply_effect(effect, actor="A")
        self.assertNotIn("copy_overrides", body.annotations)
        model.active_face = "Ancient of the Equinox"
        model.counters["+1/+1"] = 3
        engine.apply_effect(effect, actor="A")
        self.assertNotIn("copy_overrides", model.annotations)
        self.assertEqual("Ancient of the Equinox", body.annotations["copy_overrides"]["name"])
        self.assertIsNone(body.active_face)
        self.assertFalse(body.counters)
        model.active_face = "Autumnal Gloom"
        self.assertEqual("Ancient of the Equinox", engine._effective_card_data(body)["name"])
        self.assertEqual("C", body.controller)

    def test_refacing_depends_on_physical_identity_even_under_copy_history(self):
        from quorune.entry_results import begin_face_status_copy
        from quorune.record import authoritative_state_hash
        from quorune.replacement.face_status_copy import COPY_HISTORY_FIELD
        from quorune.zone_transitions import ZoneTransitionOwner

        game = self.session(7121301)
        engine = game.engine
        owner = ZoneTransitionOwner(engine)
        body = self.add(engine, "Generic Bound Body")
        double = self.add(engine, "Bonded Herdbeast // Plated Kilnbeast", seat="B", ref="double")
        modal = self.add(engine, "Monica Rambeau // Photon, Living Light", seat="C", ref="modal")
        original = engine._copyable_characteristics(double)
        for physical in (double, modal):
            begin_face_status_copy(physical, engine._copyable_characteristics(body))
            self.assertIn(COPY_HISTORY_FIELD, physical.annotations)
            before = authoritative_state_hash(game.state)
            self.assertFalse(owner.turn_face_down(physical))
            self.assertEqual(before, authoritative_state_hash(game.state))
        begin_face_status_copy(body, original)
        self.assertTrue(owner.turn_face_down(body))
        self.assertTrue(body.face_down)
        self.assertNotIn(COPY_HISTORY_FIELD, body.annotations)

    def test_physical_layout_and_orientation(self):
        engine = self.session(71202).engine
        for layout, front, back in (
            ("transform", "Autumnal Gloom", "Ancient of the Equinox"),
            ("modal_dfc", "Monica Rambeau", "Photon, Living Light"),
        ):
            with self.subTest(layout=layout):
                card = self.add(engine, f"{front} // {back}")
                record = engine.card_record(card)
                self.assertEqual(layout, record.layout)
                self.assertEqual((front, back), physical_card_transform_faces(engine, card, record))
                card.active_face = back
                self.assertEqual((back, front), physical_card_transform_faces(engine, card, record))
                for other in ("meld", "split", "flip", "normal"):
                    contrary = SimpleNamespace(layout=other, faces=record.faces)
                    self.assertIsNone(physical_card_transform_faces(engine, card, contrary))
                incomplete = SimpleNamespace(layout=layout, faces=record.faces[:1])
                self.assertIsNone(physical_card_transform_faces(engine, card, incomplete))
                card.active_face = "Unknown"
                with self.assertRaises(ValueError):
                    physical_card_transform_faces(engine, card, record)
