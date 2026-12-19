'''SQLite import through selected Oracle faces and printed type queries.'''

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from quorune.carddb import CardDatabase, build_card_database, file_sha256
from quorune.carddb_characteristics import base_card_characteristics
from quorune.model import CardInstance
from quorune.rules.face_characteristic_values import printed_face_colors


class ImportedFaceTests(unittest.TestCase):
    def load(self, reverse, *, layout="transform", keep_raw=False, stale=False):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        source, rulings, db = (Path(folder.name) / name for name in ("cards.jsonl", "r.jsonl", "c.db"))
        front = dict(name="Front", type_line="Creature", mana_cost="{W/U}", frame="green")
        card = dict(name="Front // Back", oracle_id="dual", layout=layout, colors=["R"],
                    color_identity=["B", "R"], keywords=["Devoid"],
                    card_faces=[front, dict(name="Back", type_line="Creature", **reverse)])
        if layout == "normal":
            card = dict(reverse, name="Single", type_line="Creature", oracle_id="dual", layout=layout)
        source.write_text(json.dumps(card) + "\n", encoding="utf8")
        rulings.write_text("", encoding="utf8")
        digest = file_sha256(source)
        build_card_database(source, rulings, db, include_raw=keep_raw, expected_oracle_sha256=digest)
        with CardDatabase(db, expected_oracle_sha256="0" * 64 if stale else digest) as catalog:
            return catalog.by_oracle_id("dual")

    def test_indicator_survives_compaction_and_reselection(self):
        obj = CardInstance(object_id="o", ref="o", oracle_id="dual", printed_name="Front",
                           owner="A", controller="B", zone="battlefield")
        for keep in (False, True):
            for indicator, colors in [(["G", "U"], ["U", "G"]), (["U"], ["U"]), ([], [])]:
                row = self.load(dict(color_indicator=indicator, oracle_text="Flying",
                                     printed_text="Haste", frame="red"), keep_raw=keep)
                self.assertEqual(indicator, row.faces[1]["color_indicator"])
                self.assertNotIn("colors", row.faces[1])
                self.assertNotIn("keywords", row.faces[1])
                self.assertEqual(colors, row.presentation_face(1)["colors"])
                obj.active_face = "Back"
                back = base_card_characteristics(obj, row)
                self.assertEqual(colors, back["colors"])
                self.assertEqual("Flying", back["oracle_text"])
                obj.active_face = "Front"
                self.assertEqual(["W", "U"], base_card_characteristics(obj, row)["colors"])
                obj.active_face = "Back"
                self.assertEqual(back, base_card_characteristics(obj, row))

    def test_color_presence_and_legacy_split(self):
        cost = dict(mana_cost="{2}{G}")
        for fields, expected in [({}, ["G"]), (dict(colors=None), ["G"]), (dict(colors=[]), [])]:
            row = self.load(dict(cost, **fields))
            face = json.loads(json.dumps(row.faces[1]))
            self.assertEqual("colors" in fields, "colors" in face)
            self.assertEqual(expected, printed_face_colors(face))
            self.assertEqual(expected, row.presentation_face(1)["colors"])
        explicit = self.load(dict(cost, colors=[])).faces[1]
        with self.assertRaises(ValueError):
            printed_face_colors(explicit, fixed_spell=True)
        legacy = self.load(dict(cost, colors=[]), layout="split")
        self.assertEqual(["G"], printed_face_colors(legacy.faces[1], fixed_spell=True))
        self.assertEqual(["G"], legacy.presentation_face(1)["colors"])
        devoid = self.load(dict(cost, colors=[], keywords=["Devoid"]), layout="split")
        self.assertEqual(["Devoid"], devoid.faces[1]["keywords"])
        self.assertEqual([], printed_face_colors(devoid.faces[1]))

    def test_single_face_and_conflicting_indicator(self):
        for color in "WUBRG":
            row = self.load(dict(color_indicator=[color]), layout="normal")
            self.assertEqual((color,), row.colors)
        for bad in ([], ["B"], ["U", "U"]):
            row = self.load(dict(colors=bad, color_indicator=["U"]))
            before = json.dumps(row.faces)
            with self.assertRaises(ValueError):
                row.presentation_face(1)
            self.assertEqual(before, json.dumps(row.faces))

    def test_exact_printed_types(self):
        row = self.load({})
        types = ("Artifact Battle Conspiracy Creature Dungeon Enchantment Instant Kindred Land "
                 "Phenomenon Plane Planeswalker Scheme Sorcery Vanguard").split()
        for name in types:
            item = replace(row, type_line=name)
            self.assertEqual([name], [t for t in types if item.has_type(t.lower())])
        item = replace(row, type_line="Legendary Artifact Creature — Island")
        self.assertTrue(item.is_creature)
        self.assertTrue(item.has_type("Artifact"))
        self.assertFalse(item.is_land)
        self.assertFalse(item.has_type("Legendary"))
        self.assertFalse(replace(row, type_line="Planet").has_type("Plane"))
        split = replace(row, type_line="Instant — Arcane // Sorcery")
        self.assertTrue(split.is_instant)
        self.assertTrue(split.is_sorcery)

    def test_stale_pin_prevents_lookup(self):
        with self.assertRaisesRegex(ValueError, "stale source digest"):
            self.load(dict(oracle_text="Flying", printed_text="Haste"), stale=True)

    def test_presence_flag_rejects_inconsistent_cache(self):
        for fields in (dict(colors=None), dict(colors=["R"]), dict(colors=[], colors_explicit=1)):
            face = {"colors_explicit": True, **fields}
            with self.assertRaises(ValueError):
                printed_face_colors(face)
