"""Adverse physical printing controls. These records are synthetic."""
from dataclasses import replace
import unittest

from quorune.carddb import CardRecord
from quorune.carddb_characteristics import base_card_characteristics
from quorune.model import CardInstance
from quorune.physical_face_layout import reference_faces


def printing(code="", released="", *, names=("First", "Second"), layout="transform"):
    front = dict(name=names[0], type_line="Creature", power="1", toughness="2", oracle_text="")
    back = dict(name=names[1], type_line="Artifact Creature", power="*", toughness="1+*",
                oracle_text="{T}: Add {G}.")
    return CardRecord(
        oracle_id="fixture:712", name=" // ".join(names), mana_cost="", mana_value=0,
        type_line="Creature // Artifact Creature", oracle_text="", power="1", toughness="2",
        loyalty=None, defense=None, colors=(), color_identity=(), keywords=(),
        produced_mana=(), layout=layout, released_at=released, legalities={},
        faces=(front, back), raw={"set": code} if code else {},
    )


class ReferenceFacesTests(unittest.TestCase):
    def symbols(self, card):
        front, back = reference_faces(card)
        return front["face_mark"]["symbol"], back["face_mark"]["symbol"]

    def test_legacy_set_pairs(self):
        for sets, front, back in (
            ("ori m19", "modified_planeswalker", "full_planeswalker"),
            ("isd dka avr soi mid", "sun", "crescent_moon"),
            ("emn", "full_moon", "stylized_emrakul"),
            ("xln rix", "compass_rose", "land"),
            ("neo", "closed_fan", "open_fan"),
        ):
            for code in sets.split():
                with self.subTest(code=code):
                    self.assertEqual((front, back), self.symbols(printing(code)))

    def test_ulrich_requires_both_faces_and_original_printing(self):
        names = ("Ulrich of the Krallenhorde", "Ulrich, Uncontested Alpha")
        self.assertEqual(("sun", "crescent_moon"), self.symbols(printing("EMN", names=names)))
        for pair in ((names[0], "Other"), ("Other", names[1]), names[::-1]):
            self.assertEqual((None, None), self.symbols(printing("emn", names=pair)))
        self.assertEqual(self.symbols(printing("bro")),
                         self.symbols(printing("new", "2025-01-01", names=names)))

    def test_release_boundary_and_positions(self):
        front, back = reference_faces(printing(released="2022-11-18"))
        self.assertEqual({"symbol": "one_white_triangle_up_in_black_circle",
                          "allowed_positions": ["upper_left"]}, front["face_mark"])
        self.assertEqual({"symbol": "one_white_triangle_down_in_black_circle",
                          "allowed_positions": ["upper_left", "upper_right"]}, back["face_mark"])
        for card in (printing(), printing("unknown", "2022-11-17"), printing("neo", "2025-01-01"),
                     printing(released="2025-02-30"), printing("bro", "2022-01-01")):
            self.assertEqual((None, None), self.symbols(card))

    def test_back_stats_are_detached_and_creature_only(self):
        record = printing("bro")
        front, back = reference_faces(record)
        self.assertEqual({"position": "above_power_toughness_box", "color": "gray",
                          "power": "*", "toughness": "1+*"}, front["back_stats_reminder"])
        self.assertNotIn("back_stats_reminder", back)
        self.assertEqual(("1", "2"), (front["power"], front["toughness"]))
        front["back_stats_reminder"]["power"] = "99"
        self.assertEqual("*", reference_faces(record)[0]["back_stats_reminder"]["power"])
        for changes in ({"type_line": "Enchantment — Aura"}, {"power": None}, {"toughness": ""}):
            altered = replace(record, faces=(record.faces[0], {**record.faces[1], **changes}))
            self.assertNotIn("back_stats_reminder", reference_faces(altered)[0])

    def test_modal_opposite_hints_never_grant_mana(self):
        record = printing(layout="modal_dfc")
        card = CardInstance("1", "r", record.oracle_id, record.name, "A", "A", "battlefield")
        card.active_face = "First"
        before = base_card_characteristics(card, record)
        front, back = reference_faces(record)
        self.assertEqual(("one_black_triangle_in_sideways_teardrop",
                          "two_white_triangles_in_sideways_teardrop"), self.symbols(record))
        for view, name, line in ((front, "Second", "Artifact Creature"), (back, "First", "Creature")):
            self.assertEqual(["upper_left"], view["face_mark"]["allowed_positions"])
            self.assertNotIn("back_stats_reminder", view)
            self.assertEqual({"position": "lower_left", "opposite_face": name,
                              "opposite_type_line": line}, view["hint_bar"])
            view["hint_bar"]["oracle_text"] = "{T}: Add {R}."
        self.assertEqual(before, base_card_characteristics(card, record))
        self.assertNotIn("Add", before["executable_oracle_text"])
        self.assertNotIn("hint_bar", record.presentation_face(0))
        self.assertNotIn("oracle_text", reference_faces(record)[0]["hint_bar"])

    def test_other_layouts_and_partial_cards_do_not_get_marks(self):
        for layout in ("meld", "split", "flip", "double_faced_token", "normal"):
            record = printing("bro", layout=layout)
            self.assertEqual([record.presentation_face(i) for i in range(2)], reference_faces(record))
        record = printing("bro")
        self.assertNotIn("face_mark", reference_faces(replace(record, faces=record.faces[:1]))[0])
        duplicate = replace(record, faces=record.faces[:1] * 2)
        self.assertNotIn("face_mark", reference_faces(duplicate)[0])

    def test_public_reference_preserves_selection_and_ignores_raw_claims(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        from fastapi import FastAPI, Response
        from server.deck_library_routes import register_deck_library_routes

        app = FastAPI()
        register_deck_library_routes(app)
        endpoint = next(route.endpoint for route in app.routes
                        if route.path == "/api/v1/cards/reference")
        record = printing(layout="modal_dfc")
        record.raw["card_faces"] = [
            {"face_mark": "forged", "hint_bar": {"oracle_text": "Add mana"}},
            {"face_mark": "forged", "private": "not for display"},
        ]
        runtime = SimpleNamespace(card_db=Mock())
        runtime.card_db.lookup.return_value = record
        response = Response()
        result = endpoint(response, name="Second", runtime=runtime)
        runtime.card_db.lookup.assert_called_once_with("Second", fuzzy=False)
        self.assertEqual("public, max-age=300", response.headers["Cache-Control"])
        self.assertEqual(1, result["face"])
        self.assertEqual(record.oracle_id, result["oracle_id"])
        self.assertEqual(reference_faces(record), result["faces"])
        self.assertNotIn("forged", repr(result))
        self.assertNotIn("not for display", repr(result))
        self.assertNotIn("Add mana", repr(result))

    def test_catalog_compaction_preserves_reminders_without_guessing_legacy_icons(self):
        import json
        from hashlib import sha256
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from quorune.carddb import CardDatabase, build_card_database

        with TemporaryDirectory() as directory:
            root = Path(directory)
            oracle = root / "oracle.jsonl"
            rulings = root / "rulings.jsonl"
            rulings.write_bytes(b"")
            rows = []
            for code, released in (("neo", "2022-02-18"), ("bro", "2022-11-18")):
                record = printing(code, released, names=(code + " Front", code + " Back"))
                rows.append(dict(oracle_id="fixture:" + code, set=code, released_at=released,
                                 layout=record.layout, name=record.name, card_faces=record.faces))
            # Keep the NEO names and release date as misleading clues without a set.
            unknown = dict(rows[0], oracle_id="fixture:unknown")
            del unknown["set"]
            rows.append(unknown)
            data = "".join(json.dumps(row) + "\n" for row in rows).encode()
            oracle.write_bytes(data)
            pin = sha256(data).hexdigest()
            for raw in (True, False):
                database = root / f"cards-{raw}.sqlite3"
                build_card_database(oracle, rulings, database, include_raw=raw,
                                    expected_oracle_sha256=pin)
                with CardDatabase(database, expected_oracle_sha256=pin) as db:
                    legacy = db.by_oracle_id("fixture:neo")
                    modern = db.by_oracle_id("fixture:bro")
                    unknown_card = db.by_oracle_id("fixture:unknown")
                    self.assertEqual(("closed_fan", "open_fan"), self.symbols(legacy))
                    self.assertEqual((None, None), self.symbols(unknown_card))
                    self.assertEqual(("one_white_triangle_up_in_black_circle",
                                      "one_white_triangle_down_in_black_circle"), self.symbols(modern))
                    for card in (legacy, modern, unknown_card):
                        self.assertEqual("1+*", reference_faces(card)[0]["back_stats_reminder"]["toughness"])
                        self.assertNotIn("face_mark", card.faces[0])
                        self.assertNotIn("back_stats_reminder", card.faces[0])

    def test_mana_text_stays_on_the_selected_face_across_reference_reads(self):
        record = printing(layout="modal_dfc")
        card = CardInstance("1", "r", record.oracle_id, record.name, "A", "A", "battlefield")
        expected_views = reference_faces(record)
        for name, text in (("First", ""), ("Second", "{T}: Add {G}."), ("First", "")):
            card.active_face = name
            stale = reference_faces(record)
            stale[0]["hint_bar"]["opposite_type_line"] = "Land"
            stale[1]["hint_bar"]["opposite_face"] = "Forged"
            stale[0]["face_mark"]["allowed_positions"].append("upper_right")
            self.assertEqual(expected_views, reference_faces(record))
            effective = base_card_characteristics(card, record)
            self.assertEqual(name, effective["name"])
            self.assertEqual(text, effective["executable_oracle_text"])
            self.assertNotIn("face_mark", effective)
            self.assertNotIn("hint_bar", effective)

    def test_conflicting_raw_print_identity_cannot_select_a_symbol(self):
        record = printing("neo", "2022-02-18")
        for conflict in ({"oracle_id": "other"}, {"released_at": "2024-02-18"}):
            stale = replace(record, raw={**record.raw, **conflict})
            self.assertEqual((None, None), self.symbols(stale))
            self.assertEqual("*", reference_faces(stale)[0]["back_stats_reminder"]["power"])
