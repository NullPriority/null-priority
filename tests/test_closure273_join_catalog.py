"""Catalog join regressions. Synthetic citations do not approve any printing."""
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from quorune.carddb import (
    CardDatabase, FrameDescription, PrintingReference, _combined_faces, build_card_database,
)
from quorune.compiler.original_set import OriginalSet, _NAMES
from test_original_set import Snapshot, permanent, record


class CatalogJoinTests(unittest.TestCase):
    def test_pin_and_wording(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            cards, rulings, db = (path / x for x in ("cards", "rulings", "db"))
            cards.write_bytes(json.dumps(dict(name="Card", oracle_id="id", type_line="Creature",
                                              oracle_text="Flying", printed_text="Haste")).encode() + b"\n")
            rulings.write_bytes(b"")
            digest = sha256(cards.read_bytes()).hexdigest()
            build_card_database(cards, rulings, db, expected_oracle_sha256=digest)
            with CardDatabase(db, expected_oracle_sha256=digest) as catalog:
                self.assertEqual("Flying", catalog.by_oracle_id("id").oracle_text)
                catalog.connection.execute("DELETE FROM metadata WHERE key='oracle_source_sha256'")
                with self.assertRaises(ValueError):
                    catalog.by_oracle_id("id")

    def test_types(self):
        for kind in ("Artifact", "Battle", "Creature", "Enchantment", "Planeswalker"):
            self.assertTrue(replace(record("X"), type_line=kind).is_permanent_spell)
        for kind in ("Land", "Instant", "Sorcery", "Kindred Instant"):
            self.assertFalse(replace(record("X"), type_line=kind).is_permanent_spell)

    def test_lists(self):
        # SHA256 of newline-joined names parsed independently from 524f5195a1e5.
        digests = (
            "d9f86e661a4692d5bd4cef0aaaba6cdcf19137ea5de48ed26d4f9ab98ede2432",
            "c4a1b88f0190a11155c01865e83224d5c559091b04a2ec76dc7647d1b60bb795",
            "410cfee4b54de52bfabe5e7d5854a0f9e884018a7e0bcf6ec574fbb587a34c07",
        )
        for selector, digest in zip(OriginalSet, digests, strict=True):
            names = _NAMES[selector].splitlines()
            self.assertEqual(digest, sha256("\n".join(names).encode()).hexdigest())
            host = Snapshot(permanent("p", "Mountain"))
            for name in names:
                self.assertEqual(selector is OriginalSet.CITY, selector.matches_card(record(name)))
                host.effective["p"] = name
                self.assertEqual(("p",), selector.permanent_refs(host))
                host.effective["p"] = "Mountain"
                self.assertEqual((), selector.permanent_refs(host))

    def test_split(self):
        faces = [{"name": "Alive"}, {"name": "Well"}]
        row = dict(layout="split", card_faces=faces)
        self.assertEqual(2, len(_combined_faces(row)[2]))
        for bad in ([], faces[:1], faces * 2, [faces[0], {}]):
            with self.assertRaises(ValueError):
                _combined_faces(dict(row, card_faces=bad))
        with self.assertRaises(ValueError):
            _combined_faces(dict(row, card_back_id="other"))

    def test_stale_frame(self):
        base = record("Example")
        source = b"fixture"
        ref = PrintingReference("p", base.oracle_id, sha256(source).hexdigest())
        for kind in ("Case", "Class"):
            line = "Enchantment — " + kind
            raw = dict(id="p", oracle_id=base.oracle_id, type_line=line, oracle_text="")
            row = replace(base, type_line=line, raw=raw)
            frame = FrameDescription(ref, kind, "vertical-left", "bottom",
                                     kind == "Class", 2 if kind == "Class" else 0)
            frame.verify(row, source)
            with self.assertRaises(ValueError):
                frame.verify(replace(row, oracle_text="Changed"), source)

    def test_inset_identity(self):
        from quorune.prototype_model import PrototypeSpec

        base = record("Body")
        source = b"fixture"
        ref = PrintingReference("p", base.oracle_id, sha256(source).hexdigest())
        raw = dict(id="p", oracle_id=base.oracle_id)
        spec = PrototypeSpec("{B}", 1, 1)
        text = "Prototype {B} - 1/1"
        row = replace(base, oracle_text=text, keywords=("Prototype",),
                      raw=dict(raw, oracle_text=text))
        frame = FrameDescription(ref, "Prototype", smaller_inset="below-type",
                                 inset_keyword="Prototype", prototype=spec)
        frame.verify(row, source, compiled_prototype=spec)
        with self.assertRaises(ValueError):
            frame.verify(replace(row, oracle_text="Prototype {B} - 2/2"),
                         source, compiled_prototype=spec)

        faces = [dict(name="Body", type_line="Creature"), dict(name="Warning", type_line="Instant — Omen")]
        raw.update(layout="adventure", card_faces=faces)
        cost, text, compact = _combined_faces(raw)
        omen = replace(base, layout="adventure", faces=tuple(compact), raw=raw,
                       mana_cost=cost, oracle_text=text)
        frame = FrameDescription(ref, "Omen", smaller_inset="within-text", inset_face="Warning")
        frame.verify(omen, source)
        with self.assertRaises(ValueError):
            frame.verify(replace(omen, raw=dict(raw, card_faces=faces[::-1])), source)
