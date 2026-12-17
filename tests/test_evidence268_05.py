"""Independent November 2026 printed-characteristic and payment controls."""

import unittest

from quorune.basic_land_types import BASIC_LAND_MANA
from quorune.carddb import PrintedCardFace
from quorune.carddb_characteristics import base_card_characteristics
from quorune.characteristic_evaluation import type_parts
from quorune.mana import parsed_cost
from quorune.model import CardInstance
from quorune.rules.face_characteristic_values import printed_face_mana_value
from quorune.type_subtype_vocabulary import CARD_TYPE_SUBTYPES, correlated_subtypes
from quorune.util import pay_mana_from_pool
from tests import test_impl247_08 as catalog_fixture


class PrintedObligations(unittest.TestCase):
    load = catalog_fixture.ImportedFaceTests.load

    def test_frame_and_art_are_not_rules_inputs(self):
        card = CardInstance(object_id="obj", ref="obj", oracle_id="dual", printed_name="Single",
                            owner="A", controller="B", zone="battlefield")
        for raw in (True, False):
            for frame, art in (("future", "Flying"), ("2015", "Grounded")):
                fields = dict(frame=frame, illustration_id=art, flavor_text=art,
                              mana_cost="{1}{U}", cmc=2, power="2", toughness="1")
                row = self.load(fields, layout="normal", keep_raw=raw)
                face = PrintedCardFace.from_view(row.presentation_face(0))
                self.assertEqual(("{1}{U}", ("U",)), (face.mana_cost, face.colors))
                data = base_card_characteristics(card, row)
                self.assertEqual(("{1}{U}", 2, ["U"], [], ""),
                                 tuple(data[k] for k in ("mana_cost", "mana_value", "colors",
                                                         "keywords", "oracle_text")))
                changed = self.load(dict(fields, mana_cost="{1}{B}", oracle_text="Flying",
                                         keywords=["Flying"]), layout="normal", keep_raw=raw)
                other = base_card_characteristics(card, changed)
                self.assertEqual(("{1}{B}", ["B"], ["Flying"]),
                                 (other["mana_cost"], other["colors"], other["keywords"]))

    def test_absent_cost_on_ordinary_face_ignores_indicator(self):
        for cost, expected in (("", 0), ("{0}", 0), ("{3}", 3)):
            face = dict(mana_cost=cost, color_indicator=["R"], oracle_text="{5}: Draw a card.")
            self.assertEqual(expected, printed_face_mana_value(face))

    def test_tax_cannot_replace_colorless_or_change_printed_value(self):
        cost = "{1}{C}{U}"
        need = parsed_cost(cost, commander_tax=2)
        self.assertEqual({"GENERIC": 3, "C": 1, "U": 1}, {k: v for k, v in need.items() if v})
        funds = {"C": 1, "U": 1, "G": 3}
        for explicit in (True, False):
            for pool in ({"U": 2, "G": 3}, {"C": 2, "G": 3}, {"C": 1, "U": 1, "G": 2}):
                before = dict(pool)
                with self.assertRaises(ValueError):
                    pay_mana_from_pool(pool, need, payment=pool if explicit else None)
                self.assertEqual(before, pool)
            remaining, spent = pay_mana_from_pool(funds, need, payment=funds if explicit else None)
            self.assertFalse(any(remaining.values()))
            self.assertEqual(funds, {k: v for k, v in spent.items() if v})
        self.assertEqual(3, printed_face_mana_value({"mana_cost": cost}))
        self.assertEqual(1, parsed_cost(cost)["GENERIC"])

    def check_family(self, kind, expected, foreign):
        self.assertEqual(expected, CARD_TYPE_SUBTYPES[kind])
        self.assertEqual(expected, correlated_subtypes(expected | foreign, [kind]))
        for word in expected:
            self.assertEqual(({kind}, {word}, set()), type_parts(f"{kind.title()} — {word.title()}"))

    def test_enchantment_terms_and_composite_line(self):
        terms = set("aura background cartouche case class curse plan role room rune saga shard shrine".split())
        self.check_family("enchantment", terms, {"plane", "trap", "equipment"})
        self.assertEqual(({"enchantment", "creature"}, {"god", "shrine"}, {"legendary"}),
                         type_parts("Legendary Enchantment Creature — God Shrine"))
        self.assertEqual(({"enchantment"}, set(), set()), type_parts("Enchantment"))

    def test_land_membership_differs_from_basic_status(self):
        basic = {"plains": "W", "island": "U", "swamp": "B", "mountain": "R", "forest": "G"}
        others = set("cave desert gate lair locus mine planet power-plant sphere tower town urza's".split())
        self.check_family("land", set(basic) | others, {"basic", "wastes", "shrine"})
        self.assertEqual(basic, BASIC_LAND_MANA)
        self.assertEqual(({"land"}, {"urza's", "power-plant"}, set()),
                         type_parts("Land — Urza’s Power-Plant"))

    def test_shared_spell_terms_survive_type_change(self):
        spells = set("adventure arcane lesson omen trap".split())
        for kind in ("instant", "sorcery"):
            self.check_family(kind, spells, {"aura", "curse", "wizard"})
            _, before, _ = type_parts("Instant — Arcane Trap")
            self.assertEqual({"arcane", "trap"}, correlated_subtypes(before, [kind]))
        self.assertEqual(set(), correlated_subtypes(spells, ["enchantment"]))
