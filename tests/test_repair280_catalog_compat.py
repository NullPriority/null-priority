import unittest
from types import SimpleNamespace

from quorune.carddb import _combined_faces
from quorune.rules.casting.face_queries import prospective_cast_card
from quorune.rules.casting.model import CastProposalError


class CatalogCompatibilityTests(unittest.TestCase):
    def test_catalog_only_split(self):
        for oid, name in (
            ("5db492f2-21c0-4eee-843a-509fa0d3a327", "Smelt // Herd // Saw"),
            ("a865ed92-d1aa-416a-b8cd-d4cef11b0fef", "There // They're // Their"),
            ("adfe1b07-dd82-4c39-a7a6-ded0b1c39761", "Who // What // When // Where // Why"),
        ):
            with self.subTest(oracle_id=oid, name=name):
                names = name.split(" // ")
                raw = dict(layout="split", oracle_id=oid, name=name,
                           legalities={"commander": "not_legal"},
                           card_faces=[dict(name=n, oracle_text=n) for n in names])
                _, _, faces = _combined_faces(raw)
                self.assertEqual([(f["name"], f["oracle_text"]) for f in faces],
                                 [(n, n) for n in names])
                record = SimpleNamespace(layout="split", raw=raw, faces=tuple(faces))
                host = SimpleNamespace(card_record=lambda card: record)
                for selector in names:
                    with self.subTest(selector=selector):
                        with self.assertRaisesRegex(CastProposalError, "Invalid split printing"):
                            prospective_cast_card(host, SimpleNamespace(annotations={}), selector)
                for change in (dict(oracle_id="unknown"), dict(legalities={}),
                               dict(legalities={"commander": "legal"}),
                               dict(card_faces=raw["card_faces"][::-1]), dict(card_back_id="bad")):
                    with self.subTest(change=change), self.assertRaises(ValueError):
                        _combined_faces({**raw, **change})

    def test_ordinary_split_validation(self):
        pair = [dict(name="First"), dict(name="Second")]
        raw = dict(layout="split", card_faces=pair)
        self.assertEqual(len(_combined_faces(raw)[2]), 2)
        for faces in ([], pair[:1], pair + [dict(name="Third")], [pair[0], dict(name=" ")]):
            with self.subTest(faces=faces), self.assertRaises(ValueError):
                _combined_faces(dict(raw, card_faces=faces))
