"""Independent predefined artifact expectations from the November rules."""
import unittest

from quorune.abilities import ActivatedAbility
from quorune.compiler.token_templates import fixed_token_creation_effect_template
from quorune.standard_token_abilities import standard_token_characteristics


class ArtifactTokenContractTests(unittest.TestCase):
    def ability(self, subtype, generic, *, tap=True, sorcery=False):
        template = fixed_token_creation_effect_template(f"Create a {subtype} token.")
        effect = template.effect
        self.assertEqual(subtype + " Token", effect["name"])
        definition = effect["characteristics"]
        values = standard_token_characteristics(definition)
        self.assertEqual("Token Artifact — " + subtype, values["type_line"])
        self.assertFalse(values.get("colors"))
        [raw] = values["activated_abilities"]
        ability = ActivatedAbility.from_dict(raw)
        self.assertEqual(("battlefield",), ability.zones)
        self.assertEqual({"GENERIC": generic} if generic else {},
                         {k: v for k, v in ability.mana.items() if v})
        self.assertTrue(ability.sacrifice_source)
        self.assertEqual(tap, ability.tap_source)
        self.assertEqual(sorcery, ability.sorcery_speed)
        self.assertEqual(["discard_one"] if subtype == "Blood" else [],
                         [cost.kind for cost in ability.choices])
        with self.assertRaises(ValueError):
            standard_token_characteristics(dict(definition, activated_ability_profile="unknown"))
        return ability

    def test_gold_and_treasure_require_distinct_costs_and_exactly_five_outputs(self):
        for subtype in ("Gold", "Treasure"):
            with self.subTest(subtype=subtype):
                ability = self.ability(subtype, 0, tap=subtype == "Treasure")
                self.assertTrue(ability.mana_ability)
                self.assertCountEqual([{color: 1} for color in "WUBRG"],
                                      [{k: v for k, v in mode.bundle.items() if v}
                                       for mode in ability.fixed_mana_outputs])

    def test_heartwood(self):
        from quorune.rules.red_green_mana_token import token_effect
        values = standard_token_characteristics(token_effect()["characteristics"])
        self.assertEqual("Token Artifact — Heartwood", values["type_line"])
        self.assertCountEqual(["R", "G"], values["colors"])
        [raw] = values["activated_abilities"]
        ability = ActivatedAbility.from_dict(raw)
        self.assertTrue(ability.mana_ability)
        self.assertTrue(ability.tap_source)
        self.assertFalse(ability.sacrifice_source)
        self.assertFalse(any(ability.mana.values()))
        self.assertCountEqual([{"R": 1}, {"G": 1}],
                              [{k: v for k, v in mode.bundle.items() if v}
                               for mode in ability.fixed_mana_outputs])

    def test_food(self):
        self.assertEqual("builtin:gain-life:3", self.ability("Food", 2).builtin_semantic_key)

    def test_blood(self):
        ability = self.ability("Blood", 1)
        self.assertEqual("hand", ability.choices[0].zone)
        self.assertEqual("builtin:draw:1", ability.builtin_semantic_key)

    def test_lander(self):
        self.assertEqual("builtin:fixed-basic-land-search:1:tapped",
                         self.ability("Lander", 2).builtin_semantic_key)

    def test_map(self):
        ability = self.ability("Map", 1, sorcery=True)
        self.assertEqual("builtin:explore-target", ability.builtin_semantic_key)
        self.assertEqual("you", ability.target_schema["controller"])
        self.assertTrue(ability.target_schema["creature"])
        self.assertEqual(1, ability.target_schema["count"])

    def test_mutagen(self):
        ability = self.ability("Mutagen", 1, sorcery=True)
        self.assertEqual("builtin:fixed-target-counter:+1/+1:1", ability.builtin_semantic_key)
        self.assertNotIn("controller", ability.target_schema)
        self.assertEqual(["creature"], list(ability.target_schema["types_any"]))
        self.assertEqual(1, ability.target_schema["count"])


class ColorContractTests(unittest.TestCase):
    def test_exact_color_domain(self):
        from quorune.entry_designations import EntryDesignationKind, validate_designation
        kind = EntryDesignationKind.COLOR
        self.assertCountEqual(tuple("WUBRG"), kind.values)
        for value in "WUBRG":
            self.assertEqual(value, validate_designation(kind, value))
        for invalid in ("C", "colorless", "multicolored", "WU", "", None):
            with self.subTest(value=invalid), self.assertRaises(ValueError):
                validate_designation(kind, invalid)

    def test_every_color_subset(self):
        from itertools import combinations
        from types import SimpleNamespace
        from quorune.object_query import ObjectQueryResult, ObjectQuerySpec, query_objects
        from quorune.qualified_hexproof import qualified_hexproof_prohibits
        spec = ObjectQuerySpec(zones=("battlefield",), colorless=True)
        for size in range(6):
            for colors in combinations("WUBRG", size):
                with self.subTest(colors=colors):
                    source = SimpleNamespace(colors=colors)
                    for quality, expected in (("monocolored", size == 1), ("multicolored", size >= 2)):
                        self.assertEqual(expected, qualified_hexproof_prohibits(
                            ["hexproof from " + quality], source))
                    row = ObjectQueryResult("id", "REF", "Object", "A", "A", "battlefield", colors=colors)
                    self.assertEqual(size == 0, bool(tuple(query_objects((row,), spec))))


class PlayerContractTests(unittest.TestCase):
    def test_duel_opponents_are_reciprocal_and_exclude_self(self):
        from common import load_assets, make_session, keep_all
        db, mishra, zimone = load_assets()
        self.addCleanup(db.close)
        game = make_session(db, mishra, zimone, players=2, seed=2150802)
        keep_all(game)
        engine = game.engine
        schema = {"zones": ["player"], "categories": ["player"],
                  "player_relation": "opponent", "count": 1}
        for actor, other in (("A", "B"), ("B", "A")):
            public = engine._public_target_schema(actor, schema, source_ref=None)
            self.assertEqual([other], list(public["legal_refs"]))
            self.assertNotIn(actor, public["legal_refs"])
