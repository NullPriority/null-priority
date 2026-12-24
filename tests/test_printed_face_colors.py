"""Selected-face witnesses for CR 105.2, 107.13, 202.2–202.2e and 204.2."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.ability_fragments import ColorlessCharacteristicDefinitionSpec, ability_fragment_to_dict
from quorune.all_colors import AllColorsCharacteristicDefinitionSpec
from quorune.carddb import CardDatabase, CardRecord
from quorune.carddb_characteristics import base_card_characteristics
from quorune.characteristic_evaluation import evaluate_card_characteristics
from quorune.mana_restrictions import spell_mana_spend_context, split_spell_colors
from quorune.model import CardInstance
from quorune.morph import MORPH_FACE_DOWN_ANNOTATION
from quorune.oracle_ir import compile_oracle_card
from quorune.printed_mana_cost_model import printed_phyrexian_life_payment
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.casting.face_queries import printed_phyrexian_cast_options
from quorune.rules.casting.spell_mana_payments import spell_payment_colors
from quorune.rules.copied_flip_faces import CopiedFlipFaces, capture_copied_flip_faces
from quorune.rules.face_characteristic_values import printed_face_colors
from quorune.rules.fuse_model import FUSE_HANDLER, FuseSpec
from scripts.build_test_database import build_fixture_database


class PrintedFaceColorsTests(unittest.TestCase):
    def test_literal_symbols_ignore_frame(self):
        for symbol, expected in (
            ("{W}", ["W"]), ("{U}", ["U"]), ("{B}", ["B"]),
            ("{R}", ["R"]), ("{G}", ["G"]), ("{C}", []),
            ("{11}{C}{X}{S}", []), ("{11}{C}{B}", ["B"]), ("", []),
            ("{U}{U}", ["U"]), ("{U}{R}{U}", ["U", "R"]),
        ):
            for frame in ("gold", "blue", "plain"):
                with self.subTest(symbol=symbol, frame=frame):
                    raw = {"mana_cost": symbol, "frame": frame, "color_identity": ["G"]}
                    self.assertEqual(expected, printed_face_colors(raw))
                    self.assertEqual(expected, printed_face_colors(dict(raw, colors=expected)))

    def test_complete_components_and_payment_options(self):
        cost = "{W/U}{B/P}{R}"
        variants = printed_phyrexian_cast_options(cost, x_value=0, commander_tax=0)
        self.assertEqual({(1, 0, 1, 1, 0), (0, 1, 1, 1, 0),
                          (1, 0, 0, 1, 2), (0, 1, 0, 1, 2)}, {
            (*[option["requirements"][c] for c in "WUBR"], printed_phyrexian_life_payment(option))
            for option in variants
        })
        card = CardInstance(object_id="cast", ref="cast", oracle_id="cast", printed_name="Spell",
                            owner="A", controller="A", zone="hand")
        context = spell_mana_spend_context("Instant")
        raw = {"mana_cost": cost, "type_line": "Instant", "name": "Spell", "mana_value": 3}

        def effective(view):
            self.assertEqual(("stack", "B"), (view.zone, view.controller))
            return evaluate_card_characteristics(view, dict(raw, colors=printed_face_colors(raw)))

        host = SimpleNamespace(state=SimpleNamespace(players={"A": None, "B": None, "C": None}),
                               _effective_card_data=effective)
        gate = "quorune.rules.casting.spell_mana_payments._chosen_monocolored_mana_relevant"
        with patch(gate, return_value=True):
            for option in variants:
                enriched = spell_payment_colors(host, "B", card, context, option=option)
                self.assertEqual(tuple("WUBR"), split_spell_colors(enriched)[1])
                hidden = spell_payment_colors(host, "B", card, context, option=option, face_down=True)
                self.assertEqual((), split_spell_colors(hidden)[1])
        self.assertEqual(("hand", "A"), (card.zone, card.controller))
        for cost, expected in (
            ("{HW}", ["W"]), ("{2/R}", ["R"]), ("{C/G}", ["G"]), ("{G/U/P}", ["U", "G"]),
            ("{B/P}", ["B"]), ("{W/U}", ["W", "U"]),
            ("{BLUE}{BROWN}{GARBAGE}{U/unknown}{W/B/R}", []),
        ):
            with self.subTest(cost=cost):
                self.assertEqual(expected, printed_face_colors({"mana_cost": cost}))

    def test_indicator_and_copy_round_trip(self):
        original = {"name": "First", "mana_cost": "", "color_indicator": ["G", "U"],
                    "color_identity": ["B"], "oracle_text": "Add {R}."}
        model = CopiedFlipFaces(original, dict(original, name="Second"))
        restored = CopiedFlipFaces.from_dict(json.loads(json.dumps(model.to_dict())))
        for flipped in (False, True):
            face = restored.face(flipped=flipped)
            self.assertEqual(["U", "G"], printed_face_colors(face))
            self.assertEqual(["U"], printed_face_colors(dict(face, color_indicator=["U"])))
            self.assertEqual([], printed_face_colors(dict(face, color_indicator=[])))
            self.assertEqual(["U", "R", "G"], printed_face_colors(dict(face, mana_cost="{R}")))
        self.assertEqual(model.to_dict(), restored.to_dict())

    def test_capture_uses_normal_flip_indicator_and_refuses_hidden_model(self):
        front = {"name": "First", "mana_cost": "", "color_indicator": ["G", "U"]}
        reverse = {"name": "Second", "mana_cost": "", "color_indicator": ["R"]}
        record = SimpleNamespace(layout="flip", faces=(front, reverse))
        model = CardInstance(object_id="copy", ref="copy", oracle_id="dual", printed_name="First",
                             owner="A", controller="B", zone="battlefield", active_face="Second")
        seen = []

        def copyable(view):
            seen.append(view.active_face)
            return dict(front if view.active_face == "First" else reverse, mana_value=0, colors=[])

        host = SimpleNamespace(card_record=lambda _: record, _copyable_characteristics=copyable)
        captured = capture_copied_flip_faces(host, model)
        self.assertEqual(["First", "Second"], seen)
        self.assertIsNotNone(captured)
        for flipped in (False, True):
            current = captured.current_values(flipped=flipped)
            self.assertEqual("Second" if flipped else "First", current["name"])
            self.assertEqual(["U", "G"], printed_face_colors(current))
        self.assertEqual(["R"], reverse["color_indicator"])
        self.assertEqual("Second", model.active_face)
        model.face_down = True
        self.assertIsNone(capture_copied_flip_faces(host, model))
        self.assertEqual(["First", "Second"], seen)

    def test_reject_stale_and_malformed_without_mutation(self):
        for raw in (
            {"colors": ["G"], "color_indicator": []},
            {"colors": ["U"], "color_indicator": ["U", "G"]},
            {"colors": ["U", "G"], "color_indicator": ["U"]},
            {"colors": ["C"]}, {"colors": "U"}, {"colors": ["U", "U"]},
            {"color_indicator": "UG"}, {"color_indicator": ["G", "G"]},
            {"colors": ["U"], "color_indicator": [None]},
        ):
            before = deepcopy(raw)
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                printed_face_colors(raw)
            self.assertEqual(before, raw)

    def test_selected_face_and_definition_layers(self):
        front = {"name": "Front", "type_line": "Creature", "mana_cost": "{R}",
                 "colors": ["R"], "frame": "blue"}
        back = {"name": "Reverse", "type_line": "Creature", "mana_cost": "",
                "color_indicator": ["G", "U"], "frame": "red"}
        record = CardRecord(
            oracle_id="dual", name="Front // Reverse", mana_cost="{R}", mana_value=1,
            type_line="Creature", oracle_text="", power="2", toughness="2", loyalty=None,
            defense=None, colors=("R",), color_identity=("B", "R", "G", "U"),
            keywords=(), produced_mana=(), layout="transform", released_at="",
            legalities={}, faces=(front, back), raw={},
        )
        card = CardInstance(object_id="dual", ref="dual", oracle_id="dual", printed_name="Front",
                            owner="A", controller="B", zone="battlefield")
        card.active_face = "Reverse"
        base = base_card_characteristics(card, record)
        self.assertEqual(["U", "G"], base["colors"])
        self.assertEqual(1, base["mana_value"])
        for definition, expected in (
            (AllColorsCharacteristicDefinitionSpec(), set("WUBRG")),
            (ColorlessCharacteristicDefinitionSpec(), set()),
        ):
            values = dict(base, ability_fragments=[ability_fragment_to_dict(definition)])
            self.assertEqual(expected, set(evaluate_card_characteristics(card, values)["colors"]))
        card.face_down = True
        card.annotations[MORPH_FACE_DOWN_ANNOTATION] = {
            "name": "", "mana_cost": "", "mana_value": 0, "text": "", "supertypes": [],
            "card_types": ["Creature"], "subtypes": [], "colors": [], "abilities": [],
            "power": 2, "toughness": 2,
        }
        self.assertEqual([], evaluate_card_characteristics(card, base)["colors"])
        card.face_down = False
        card.annotations.pop(MORPH_FACE_DOWN_ANNOTATION)
        card.active_face = "Front"
        self.assertEqual(["R"], base_card_characteristics(card, record)["colors"])
        card.active_face = "Reverse"
        self.assertEqual(base, base_card_characteristics(card, record))

    def test_explicit_devoid_and_compact_fallback(self):
        raw = {"mana_cost": "{2}{U}", "colors": []}
        self.assertEqual(["U"], printed_face_colors(raw))
        self.assertEqual([], printed_face_colors(dict(raw, keywords=["Devoid"])))
        self.assertEqual(["U"], printed_face_colors(dict(raw, keywords=["Devoid 2"])))
        self.assertEqual(["U"], printed_face_colors(dict(raw, keywords="Devoid")))
        self.assertEqual(["U"], printed_face_colors(dict(raw, oracle_text="Target gains Devoid.")))

    def test_fuse_compiler_rejects_stale_half_and_preserves_codec(self):
        fixtures = Path(__file__).resolve().parent / "fixtures"
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "faces.sqlite3"
            build_fixture_database([fixtures / "bound-effect-program-cards.json",
                                    fixtures / "fuse-cards.json"], database)
            db = CardDatabase(database)
            try:
                original = db.lookup("Alive // Well")
            finally:
                db.close()
        registry = load_default_capability_registry()

        def declarations(record):
            ir = compile_oracle_card(record, capability_registry=registry,
                                     capability_profile="commander_review")
            return [FuseSpec.from_dict(handler["fuse"]) for face in ir.faces
                    for node in face.nodes for handler in node.handlers
                    if handler.get("handler_id") == FUSE_HANDLER]

        left, right = original.faces
        spec, = declarations(original)
        self.assertEqual(("G",), spec.left.colors)
        self.assertEqual(("W",), spec.right.colors)
        self.assertEqual(["W", "G"], spec.characteristic_values()["colors"])
        self.assertEqual(spec, FuseSpec.from_dict(json.loads(json.dumps(spec.to_dict()))))
        valid = replace(original, faces=(dict(left, colors=["G"]), right))
        self.assertEqual([spec], declarations(valid))
        for colors in (["R"], ["G", "W"], ["G", "G"], "G"):
            changed = replace(original, faces=(dict(left, colors=colors), right))
            with self.subTest(colors=colors):
                self.assertEqual([], declarations(changed))
        self.assertEqual([spec], declarations(original))
