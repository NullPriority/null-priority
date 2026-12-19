from __future__ import annotations

import unittest
from dataclasses import replace
from types import SimpleNamespace

from test_nonmodal_face_mana_value import face_card, face_record
from quorune.engine import CommanderEngine
from quorune.rules.casting.face_queries import (
    cast_resolution_is_trusted, current_printed_cast_mana_cost,
    prospective_cast_card, selected_cast_program,
)
from quorune.rules.casting.model import CastProposalError, CastProposalRequest
from quorune.rules.casting.proposal import _cast_face


class BoundFaceTests(unittest.TestCase):
    def setUp(self):
        self.record = face_record()
        self.copy = face_card(zone="outside", object_kind="card_copy", active_face=None)
        self.request = CastProposalRequest("A", self.copy.ref, ("outside",))
        self.host = SimpleNamespace(
            card_record=lambda card: self.record,
            _select_cast_face=lambda record, name: CommanderEngine._select_cast_face(None, record, name),
            _trusted_generic_spell=CommanderEngine._trusted_generic_spell,
            state=SimpleNamespace(config=SimpleNamespace(semantic_policy="trusted_only")),
            semantics={},
        )

    def test_transformed_copy_needs_authority_and_rejects_conflicting_face(self):
        def select(request):
            return _cast_face(self.host, request, self.record, self.copy)

        self.assertEqual("Front", select(self.request)["name"])
        with self.assertRaises(CastProposalError) as denied:
            select(replace(self.request, face="Back"))
        self.assertEqual("transform_back_face", denied.exception.reason)
        forced = replace(self.request, required_face="Back")
        face = select(forced)
        view = prospective_cast_card(self.host, self.copy, face["name"])
        key, _ = selected_cast_program(self.host, forced, self.record, face, None, view)
        self.assertEqual(self.record.oracle_id + ":spell:Back", key)
        with self.assertRaises(CastProposalError) as conflict:
            selected_cast_program(self.host, replace(forced, face="Front"), self.record, face, None, view)
        self.assertEqual("stale_face_permission", conflict.exception.reason)
        self.assertIsNone(self.copy.active_face)
        self.assertEqual({}, self.copy.annotations)

    def test_modal_copy_uses_bound_price_and_only_selected_resolution_type(self):
        for spell_index in (0, 1):
            with self.subTest(spell_index=spell_index):
                faces = tuple(
                    {**face, "type_line": "Artifact" if index == spell_index else "Instant",
                     "mana_cost": ("{G}", "{2}{U}")[index]}
                    for index, face in enumerate(face_record().faces)
                )
                self.record = face_record(layout="modal_dfc", faces=faces)
                for index, face in enumerate(faces):
                    request = replace(self.request, face=face["name"])
                    selected = _cast_face(self.host, request, self.record, self.copy)
                    view = prospective_cast_card(self.host, self.copy, selected["name"])
                    nested = prospective_cast_card(self.host, view)
                    self.assertEqual(face["name"], nested.active_face)
                    self.assertEqual(face["mana_cost"], current_printed_cast_mana_cost(
                        self.host, nested, self.record))
                    self.assertEqual(index == spell_index, cast_resolution_is_trusted(
                        self.host, self.record, selected, None))
                    with self.assertRaises(CastProposalError):
                        prospective_cast_card(self.host, nested, faces[1 - index]["name"])
                    self.assertEqual(face["name"], view.active_face)
                    self.assertIsNone(self.copy.active_face)
