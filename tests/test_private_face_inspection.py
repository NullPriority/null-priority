import unittest

import test_activated_self_transform as fixtures
from quorune.projection import StateProjector
from quorune.projection_packets import ProjectionCursor


class FaceInspectionTests(unittest.TestCase):
    session = fixtures.ActivatedTransformRuntimeTests.session
    add = fixtures.ActivatedTransformRuntimeTests.add

    @classmethod
    def setUpClass(cls):
        fixtures.ActivatedTransformRuntimeTests.setUpClass.__func__(cls)
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.addClassCleanup(cls.db.close)

    def test_private_double_face_definitions(self):
        engine = self.session(71204).engine
        for layout, names in (
            ("modal_dfc", ["Monica Rambeau", "Photon, Living Light"]),
            ("transform", ["Autumnal Gloom", "Ancient of the Equinox"]),
        ):
            with self.subTest(layout=layout):
                card = self.add(engine, " // ".join(names), zone="hand")
                record = engine.card_record(card)
                self.assertEqual(layout, record.layout)
                projector = StateProjector(self.db, engine.state)
                epoch = object()
                for principal in ("pilot:A", "pilot:B", "spectator"):
                    packet = projector.packet(principal, ProjectionCursor(),
                                              force_full=True, observation_epoch=epoch)
                    rows = [row for row in packet.get("defs", [])
                            if row["cid"] == card.oracle_id[:8]]
                    if principal == "pilot:A":
                        self.assertEqual(1, len(rows))
                        faces = rows[0]["faces"]
                        self.assertEqual(names, [face["n"] for face in faces])
                        self.assertEqual([face["type_line"] for face in record.faces],
                                         [face["t"] for face in faces])
                    else:
                        self.assertEqual([], rows)
                        for name in names:
                            self.assertNotIn(name, str(packet))
