import unittest
from dataclasses import replace
from types import SimpleNamespace

from quorune.engine import CommanderEngine
from quorune.rules.casting.face_queries import (
    current_printed_cast_mana_cost, offered_cast_methods, prospective_cast_card,
    selected_cast_program,
)
from quorune.rules.casting.model import CastProposalError, CastProposalRequest
from quorune.rules.casting.proposal import _cast_face
from test_nonmodal_face_mana_value import face_card, face_record


class CopyAnnouncementTests(unittest.TestCase):
    def setUp(self):
        self.copy = face_card(zone="outside", object_kind="card_copy", active_face=None)
        self.record = face_record()
        self.host = SimpleNamespace(
            card_record=lambda card: self.record,
            _select_cast_face=lambda record, name: CommanderEngine._select_cast_face(None, record, name),
            _trusted_generic_spell=CommanderEngine._trusted_generic_spell,
            state=SimpleNamespace(config=SimpleNamespace(semantic_policy="trusted_only")),
            semantics={},
        )

    def test_modal_copy_nested_offers_and_price_keep_original_choice(self):
        faces = tuple({**face, "mana_cost": cost} for face, cost in zip(
            self.record.faces, ("{G}", "{2}{U}"), strict=True))
        self.record = replace(self.record, layout="modal_dfc", faces=faces)
        for index, face in enumerate(faces):
            with self.subTest(name=face["name"]):
                view = prospective_cast_card(self.host, self.copy, face["name"])
                self.assertEqual(((None, face["name"]),), offered_cast_methods(self.host, view))
                self.assertEqual(face["mana_cost"], current_printed_cast_mana_cost(
                    self.host, view, self.record))
                changed = replace(view, active_face=faces[1 - index]["name"])
                for query in (
                    lambda: offered_cast_methods(self.host, changed),
                    lambda: current_printed_cast_mana_cost(self.host, changed, self.record),
                    lambda: prospective_cast_card(self.host, changed),
                ):
                    with self.assertRaises(CastProposalError) as caught:
                        query()
                    self.assertEqual("stale_face_permission", caught.exception.reason)
                self.assertEqual(face["name"], view.active_face)
        self.assertIsNone(self.copy.active_face)
        self.assertEqual({}, self.copy.annotations)

    def test_required_back_rejects_divergent_frozen_submission(self):
        for submitted in ("Front", False, "", "back"):
            with self.subTest(submitted=submitted):
                request = CastProposalRequest.from_submission(
                    "A", {"card": self.copy.ref, "from": "outside", "face": submitted},
                    required_face="Back",
                )
                request = replace(request, face="Back")
                face = _cast_face(self.host, request, self.record, self.copy)
                view = prospective_cast_card(self.host, self.copy, face["name"])

                def program():
                    return selected_cast_program(self.host, request, self.record, face, None, view)

                if submitted == "back":
                    self.assertEqual(self.record.oracle_id + ":spell:Back", program()[0])
                else:
                    with self.assertRaises(CastProposalError) as caught:
                        program()
                    self.assertEqual("stale_face_permission", caught.exception.reason)
                self.assertIsNone(self.copy.active_face)
                self.assertEqual({}, self.copy.annotations)
