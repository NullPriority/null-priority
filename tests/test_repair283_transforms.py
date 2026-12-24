import unittest
from dataclasses import replace
from types import SimpleNamespace as NS

import test_activated_self_transform as fixtures
from quorune.carddb_characteristics import base_card_characteristics
from quorune.card_inspection_projection import CardInspectionProjection
from quorune.composition_face_changes import commit_face_down_status
from quorune.defined_token_faces import (
    DEFINED_TOKEN_ACTIVE_FACE_FIELD, DEFINED_TOKEN_FACES_FIELD, incubator_definition,
)
from quorune.morph import MORPH_FACE_DOWN_ANNOTATION, MorphError, face_down_characteristics
from quorune.permanent_transform import physical_entry_plan
from quorune.physical_face_layout import reference_faces
from quorune.record import authoritative_state_hash
from quorune.rules.composition_faces import _physical_turn_up_face
from quorune.rules.copied_flip_faces import FLIPPED_STATUS
from quorune.zone_transitions import ZoneTransitionOwner


class FaceTests(unittest.TestCase):
    session = fixtures.ActivatedTransformRuntimeTests.session
    add = fixtures.ActivatedTransformRuntimeTests.add
    layouts = ("Bonded Herdbeast // Plated Kilnbeast", "Monica Rambeau // Photon, Living Light")

    @classmethod
    def setUpClass(cls):
        fixtures.ActivatedTransformRuntimeTests.setUpClass.__func__(cls)
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.addClassCleanup(cls.db.close)

    def test_marks(self):
        engine = self.session(28371).engine
        record = engine.card_record(self.add(engine, self.layouts[0], seat="C", ref="marks"))
        for code, date, pair in (
            ("ori", "", ("modified_planeswalker", "full_planeswalker")),
            ("neo", "", ("closed_fan", "open_fan")),
            ("bro", "2023-01-01", (None, None)),
            ("", "2017-01-01", (None, None)),
        ):
            views = reference_faces(replace(record, raw={"set": code}, released_at=date))
            self.assertEqual(tuple(v["face_mark"]["symbol"] for v in views), pair)

    def test_repair283_transforms_FaceTests_copy(self):
        definition = incubator_definition()
        values = {DEFINED_TOKEN_FACES_FIELD: definition.to_dict(),
                  DEFINED_TOKEN_ACTIVE_FACE_FIELD: definition.back.name}
        card = NS(zone="stack", face_down=False, is_token=True, annotations={"copy_overrides": values})
        for face in (None, definition.back.name):
            self.assertEqual(physical_entry_plan(None, card, face).face, definition.back.name)
        self.assertIsNone(physical_entry_plan(None, card, definition.front.name).destination)
        values[DEFINED_TOKEN_ACTIVE_FACE_FIELD] = None
        self.assertIsNone(physical_entry_plan(None, card, definition.front.name).destination)

    def test_repair283_transforms_FaceTests_zones(self):
        engine = self.session(28372).engine
        for seat, name in zip("BC", self.layouts):
            card = self.add(engine, name, seat=seat, zone="hand", ref="zone_" + seat)
            record = engine.card_record(card)
            front, back = record.faces
            record = replace(record, keywords=("BackOnly",), produced_mana=("G",),
                             faces=(dict(front, keywords=[], produced_mana=[]), back))
            card.active_face = back["name"]
            card.annotations["prospective_cast_face"] = 1
            result = base_card_characteristics(card, record)
            self.assertEqual((result["name"], result["keywords"], result["produced_mana"]),
                             (front["name"], [], []))
            card.annotations["prospective_cast_face"] = True
            self.assertEqual(base_card_characteristics(card, record)["name"], back["name"])
            stack = replace(card, zone="stack", annotations={})
            self.assertEqual(physical_entry_plan(engine, stack, None).face, back["name"])
            stack.active_face = None
            self.assertIsNone(physical_entry_plan(engine, stack, None).destination)

    def test_repair283_transforms_FaceTests_hidden(self):
        game = self.session(28373)
        for seat, name in zip("AD", self.layouts):
            card = self.add(game.engine, name, seat=seat, zone="hand", ref="hidden_" + seat)
            record = game.engine.card_record(card)
            front, back = record.faces
            hidden = replace(card, zone="stack", face_down=True, active_face=back["name"],
                             annotations={MORPH_FACE_DOWN_ANNOTATION: face_down_characteristics("morph")})
            before = authoritative_state_hash(game.state)
            self.assertIsNone(physical_entry_plan(game.engine, hidden, back["name"]).face)
            self.assertEqual(_physical_turn_up_face(game.engine, hidden, is_token=False, record=record),
                             (front["name"], front["type_line"]))
            host = NS(card_db=self.db, _card_visible=lambda obj, who: who == obj.owner)
            for viewer in "ABCD":
                obj = {}
                CardInspectionProjection._add_printed_sides(host, obj, hidden, viewer)
                if viewer == seat:
                    self.assertEqual([v["name"] for v in obj["printed_sides"]], name.split(" // "))
                else:
                    self.assertEqual(obj, {})
            hidden.annotations.clear()
            with self.assertRaises(MorphError):
                physical_entry_plan(game.engine, hidden, None)
            self.assertEqual(before, authoritative_state_hash(game.state))

    def test_repair283_transforms_FaceTests_meld(self):
        game = self.session(28374)
        card = self.add(game.engine, self.layouts[0], seat="D", ref="meld")
        record = replace(game.engine.card_record(card), layout="meld")
        host = NS(card_db=NS(by_oracle_id=lambda oid: record), _card_visible=lambda c, who: who == "D")
        before = authoritative_state_hash(game.state)
        self.assertFalse(commit_face_down_status(NS(state=game.state, host=host), card))
        self.assertEqual(before, authoritative_state_hash(game.state))
        view = NS(is_token=False, object_kind="card", permanent_composition=None,
                  oracle_id=record.oracle_id, printing=NS(faces=("front", "reverse")))
        for viewer in "ABCD":
            obj = {}
            CardInspectionProjection._add_printed_sides(host, obj, view, viewer)
            self.assertEqual(obj, {"printed_side_indices": [0, 1]} if viewer == "D" else {})

    def test_repair283_transforms_FaceTests_departure(self):
        import copy
        from quorune.engine import CommanderEngine
        from quorune.model import GameState
        from quorune.session import CommanderSession, _state_projector

        base = self.session(28375)
        snapshot = copy.deepcopy(base.state.to_dict())
        semantics = base.engine.semantics

        def run():
            engine = CommanderEngine(self.db, GameState.from_dict(copy.deepcopy(snapshot)), semantics)
            game = CommanderSession(self.db, engine, _state_projector(self.db, engine))
            owner = ZoneTransitionOwner(game.engine)
            card = self.add(game.engine, self.layouts[0], seat="B", ref="leave")
            record = game.engine.card_record(card)
            card.active_face = record.faces[1]["name"]
            card.annotations[FLIPPED_STATUS] = True
            exiled = owner.move_card(card.object_id, "exile", reason="blink")
            self.assertNotIn(FLIPPED_STATUS, exiled.annotations)
            returned = owner.move_card(exiled.object_id, "battlefield", controller="B",
                                       putting_player="B", reason="blink")
            self.assertEqual(returned.active_face, record.faces[0]["name"])
            self.assertNotIn(FLIPPED_STATUS, returned.annotations)
            return authoritative_state_hash(game.state)

        self.assertEqual(run(), run())

    def test_repair283_transforms_FaceTests_land(self):
        engine = self.session(28376).engine
        card = self.add(engine, self.layouts[1], seat="A", zone="hand", ref="land")
        record = engine.card_record(card)
        record = replace(record, faces=(record.faces[0], {"name": "Coast", "type_line": "Land"}))
        host = NS(card_record=lambda _: record, state=NS(day_night="day"))
        self.assertEqual(physical_entry_plan(host, card, "Coast").face, "Coast")
        self.assertIsNone(physical_entry_plan(host, card, "Other").destination)
        self.assertEqual(physical_entry_plan(host, card, None).face, record.faces[0]["name"])
