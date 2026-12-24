from copy import deepcopy
from dataclasses import replace
import unittest

from test_nonmodal_face_mana_value import face_card, face_record
from quorune.carddb_characteristics import base_card_characteristics
from quorune.defined_token_faces import CopiableTokenFace
from quorune.rules.room_copy_values import room_copy_characteristics
from quorune.shared_type_doors import SHARED_TYPE_COPY_FIELD, SharedTypeDoors


class RoomProjectionTests(unittest.TestCase):
    def setUp(self):
        self.names = ("Atrium", "Gallery")
        line = "Enchantment — Room"
        self.record = face_record(layout="split", type_line=line, faces=tuple(
            dict(name=name, type_line=line, mana_cost=cost, mana_value=mv,
                 colors=["U"], oracle_text=text)
            for name, cost, mv, text in (
                ("Atrium", "{U}", 1, "First text."),
                ("Gallery", "{2}{U}", 3, "Second text."),
            )
        ))
        self.values = {SHARED_TYPE_COPY_FIELD: [
            CopiableTokenFace(face["name"], {
                **face, "display_text": face["oracle_text"], "oracle_text": "",
                "keywords": [], "produced_mana": [], "activated_abilities": [],
            }).to_dict() for face in self.record.faces
        ]}

    def test_mask_parity_and_relocking(self):
        snapshot = deepcopy(self.values)
        left, right = self.names
        doors = SharedTypeDoors(self.names)
        for state, name, cost, mv, text in (
            (doors, "", "", 0, ""),
            (doors.unlock(left), left, "{U}", 1, "First text."),
            (doors.unlock(right), right, "{2}{U}", 3, "Second text."),
            (doors.unlock(right).unlock(left), "Atrium // Gallery", "{U} // {2}{U}", 4,
             "First text.\nSecond text."),
        ):
            with self.subTest(mask=state.unlocked):
                card = face_card(shared_type_doors=state, active_face=left)
                printed = base_card_characteristics(card, self.record)
                view = replace(card, shared_type_doors=replace(state, printed=False),
                               annotations={"copy_overrides": self.values})
                copied = room_copy_characteristics(view, self.values)
                for result, key in ((printed, "oracle_text"), (copied, "display_text")):
                    self.assertEqual((name, cost, mv, text, "Enchantment — Room"),
                                     (result["name"], result["mana_cost"], result["mana_value"],
                                      result[key], result["type_line"]))
                self.assertEqual("", copied["executable_oracle_text"])
                self.assertEqual(snapshot[SHARED_TYPE_COPY_FIELD], copied[SHARED_TYPE_COPY_FIELD])
                for face in state.unlocked:
                    self.assertEqual(state, state.lock(face).unlock(face))
        self.assertEqual(snapshot, self.values)

    def test_pending_copy_uses_recipient_positions_only(self):
        card = face_card(active_face="Atrium", shared_type_doors=None)
        self.assertEqual("", room_copy_characteristics(card, self.values)["name"])
        old = SharedTypeDoors(("Old left", "Old right"), ("Old right",), printed=False)
        preview = replace(card, shared_type_doors=old)
        self.assertEqual("Gallery", room_copy_characteristics(preview, self.values)["name"])
        spell = replace(card, zone="stack")
        self.assertEqual("Atrium", room_copy_characteristics(spell, self.values)["name"])
