"""Wave 4 rules compendium verification tests for CR 202, 204, 205, and 800."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import keep_all, load_assets, make_session, pass_current
from quorune.characteristic_evaluation import evaluate_card_characteristics, type_parts
from quorune.continuous_effect_model import ContinuousEffect, ContinuousOperation, Layer
from quorune.model import CardInstance
from quorune.record import replay_record
from quorune.rules.face_characteristic_values import (
    current_face_mana_value,
    printed_face_colors,
    printed_face_mana_value,
)
from quorune.rules.symbol_mana_value import mana_value_of_cost
from native_database_fixture import native_database_teardown


class RulesCompendiumWave4Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_wave4_cr202_2_printed_colors_mono_multi_hybrid_phyrexian_and_colorless(self):
        # Positive: colorless (202.2b), mono, multicolor (202.2c), hybrid & Phyrexian (202.2d)
        self.assertEqual([], printed_face_colors({"mana_cost": "{3}"}))
        self.assertEqual([], printed_face_colors({"mana_cost": "{C}{C}"}))
        self.assertEqual([], printed_face_colors({"mana_cost": ""}))
        self.assertEqual(["U"], printed_face_colors({"mana_cost": "{2}{U}"}))
        self.assertEqual(["W", "B"], printed_face_colors({"mana_cost": "{W}{B}"}))
        self.assertEqual(["U", "R"], printed_face_colors({"mana_cost": "{U/R}"}))
        self.assertEqual(["G"], printed_face_colors({"mana_cost": "{2/G}"}))
        self.assertEqual(["B"], printed_face_colors({"mana_cost": "{B/P}"}))
        self.assertEqual(["R", "G"], printed_face_colors({"mana_cost": "{R/G/P}"}))
        # Interaction: color indicator combines/defines printed colors (202.2e / 204.2)
        self.assertEqual(["G"], printed_face_colors({"mana_cost": "", "color_indicator": ["G"]}))
        self.assertEqual(["U", "B"], printed_face_colors({"mana_cost": "", "color_indicator": ["B", "U"]}))
        # Negative: malformed/duplicate/unknown color indicator fails closed
        for bad in (["Z"], ["R", "R"], "R", [1]):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    printed_face_colors({"mana_cost": "", "color_indicator": bad})

    def test_wave4_cr202_3_mana_value_basics_x_hybrid_phyrexian_and_back_face(self):
        # Positive: 202.3, 202.3a (no cost -> 0), 202.3e (X=0 off stack), 202.3f (hybrid largest), 202.3g (Phyrexian=1)
        self.assertEqual(0.0, mana_value_of_cost(""))
        self.assertEqual(4.0, mana_value_of_cost("{2}{U}{U}"))
        self.assertEqual(2.0, mana_value_of_cost("{X}{X}{R}{R}"))
        self.assertEqual(2.0, mana_value_of_cost("{2/W}"))
        self.assertEqual(1.0, mana_value_of_cost("{W/U}"))
        self.assertEqual(2.0, mana_value_of_cost("{1}{W/P}"))
        self.assertEqual(3.0, printed_face_mana_value({"mana_cost": "{1}{B}{R}"}))
        self.assertEqual(0.0, printed_face_mana_value({"mana_cost": ""}))
        # Interaction: CR 202.3b transforming back face uses front face mana cost
        class _TransformRecord:
            layout = "transform"
            faces = (
                {"name": "Front Face", "mana_cost": "{2}{G}"},
                {"name": "Back Face", "mana_cost": ""},
            )
        self.assertEqual(3.0, current_face_mana_value(_TransformRecord(), {"name": "Back Face", "mana_cost": ""}))
        self.assertEqual(3.0, current_face_mana_value(_TransformRecord(), {"name": "Front Face", "mana_cost": "{2}{G}"}))
        # Negative: boolean / negative printed mana value fails closed
        with self.assertRaises(ValueError):
            printed_face_mana_value({"cmc": True})
        with self.assertRaises(ValueError):
            printed_face_mana_value({"cmc": -1})

    def test_wave4_cr204_2_color_indicator_and_layer_five_override(self):
        card = CardInstance(
            object_id="w4-ci-1", ref="w4-ci-1", oracle_id="w4-ci-1",
            printed_name="Indicator Probe", owner="A", controller="A", zone="battlefield",
        )
        base = {
            "name": "Indicator Probe", "mana_cost": "", "mana_value": 0,
            "type_line": "Creature — Insect", "oracle_text": "",
            "colors": ["G"], "color_indicator": ["G"],
            "keywords": [], "power": "1", "toughness": "1",
            "ability_fragments": [], "activated_abilities": [],
        }
        evaluated = evaluate_card_characteristics(card, base)
        self.assertEqual(["G"], evaluated["colors"])
        self.assertEqual(["G"], evaluated["color_indicator"])
        # Interaction: Layer 5 color-setting effect overrides color indicator's color (CR 105.3 / 202.2f)
        set_blue = ContinuousEffect(
            effect_id="w4-blue", source_id="src", layer=Layer.COLOR, sublayer="5", timestamp=1,
            operations=(ContinuousOperation("set_colors", ("U",)),),
        )
        overridden = evaluate_card_characteristics(card, base, runtime_effects=(set_blue,))
        self.assertEqual(["U"], overridden["colors"])
        # Negative: printed face colors without explicit colors still rejects invalid indicator
        with self.assertRaises(ValueError):
            printed_face_colors({"mana_cost": "", "color_indicator": ["purple"]})

    def test_wave4_cr205_2b_2c_4g_multitype_tokens_and_snow(self):
        # 205.2b: multiple card types; 205.4g: snow supertype independent of card type
        card_types, subtypes, supertypes = type_parts("Snow Artifact Creature — Construct")
        self.assertEqual({"artifact", "creature"}, card_types)
        self.assertEqual({"construct"}, subtypes)
        self.assertEqual({"snow"}, supertypes)
        # Negative: non-snow permanent has no snow supertype
        ct2, sub2, sup2 = type_parts("Artifact Creature — Construct")
        self.assertEqual({"artifact", "creature"}, ct2)
        self.assertEqual({"construct"}, sub2)
        self.assertEqual(set(), sup2)
        # 205.2c: tokens carry card types even though they aren't cards
        token = CardInstance(
            object_id="w4-tok-1", ref="w4-tok-1", oracle_id="w4-tok-1",
            printed_name="Construct", owner="A", controller="A", zone="battlefield", is_token=True,
        )
        base = {
            "name": "Construct", "mana_cost": "", "mana_value": 0,
            "type_line": "Artifact Creature — Construct", "oracle_text": "",
            "colors": [], "keywords": [], "power": "2", "toughness": "2",
            "ability_fragments": [], "activated_abilities": [],
        }
        evaluated = evaluate_card_characteristics(token, base)
        self.assertTrue(token.is_token)
        self.assertIn("Artifact", evaluated["type_line"])
        self.assertIn("Creature", evaluated["type_line"])
        self.assertNotIn("Snow", evaluated["type_line"])

    def test_wave4_cr800_6_multiplayer_free_first_mulligan_and_replay(self):
        session = make_session(self.db, self.mishra, self.zimone, players=4, seed=80060)
        # Positive + Multiplayer: first mulligan is free (draws 7, 0 bottomed)
        self.assertTrue(session.act("pilot:A", {"a": "mulligan"}).ok)
        for seat in "BCD":
            self.assertTrue(session.act(f"pilot:{seat}", {"a": "keep"}).ok)
        self.assertEqual(1, session.state.players["A"].mulligans_taken)
        self.assertEqual(7, len(session.state.players["A"].zones["hand"]))
        # Negative: wrong actor cannot mulligan for seat A
        self.assertFalse(session.act("pilot:B", {"a": "mulligan"}).ok)
        # Interaction: second counted mulligan requires bottoming 1
        self.assertTrue(session.act("pilot:A", {"a": "mulligan", "override_reason": "Wave 4 counted check"}).ok)
        packet = session.packet("pilot:A")
        self.assertEqual("mulligan.bottom", packet["decision"]["kind"])
        self.assertEqual(1, packet["decision"]["ctx"]["count"])
        card_id = packet["decision"]["ctx"]["hand"][0]["id"]
        self.assertTrue(session.act("pilot:A", {"a": "bottom", "cs": [card_id]}).ok)
        self.assertEqual(6, len(session.state.players["A"].zones["hand"]))
        self.assertTrue(session.act("pilot:A", {"a": "keep"}).ok)
        # Replay: saved record verifies identically
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / "cr800_6"
            session.save(target)
            self.assertTrue(replay_record(target, self.db, verify=True)["ok"])

    def test_wave4_cr800_7_starting_player_draws_first_multiplayer_turn_and_replay(self):
        session = make_session(self.db, self.mishra, self.zimone, players=4, seed=80070)
        keep_all(session)
        self.assertEqual(("beginning", "upkeep"), (session.state.phase, session.state.step))
        self.assertEqual(7, len(session.state.players["A"].zones["hand"]))
        # Negative: non-priority seat cannot pass priority
        self.assertFalse(session.act("pilot:D", {"a": "pass"}).ok)
        # Positive + Multiplayer + Interaction: passing upkeep enters draw step and draws card #8
        for _ in range(4):
            pass_current(session)
        self.assertEqual(("beginning", "draw"), (session.state.phase, session.state.step))
        self.assertEqual(8, len(session.state.players["A"].zones["hand"]))
        # Replay: saved record verifies identically
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / "cr800_7"
            session.save(target)
            self.assertTrue(replay_record(target, self.db, verify=True)["ok"])


if __name__ == "__main__":
    unittest.main()
