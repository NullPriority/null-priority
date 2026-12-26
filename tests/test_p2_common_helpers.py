"""Focused unit tests for token, schema-version, and closed-mapping helpers in p2_common."""
from __future__ import annotations

import unittest

from quorune.rules.p2_common import (
    require_closed_mapping,
    require_schema_version,
    token_characteristics,
    token_spec,
)


class _CustomError(ValueError):
    pass


class TokenHelpersTests(unittest.TestCase):
    def test_token_characteristics_key_order_types_and_mutability(self):
        colors = ["W", "U"]
        keywords = ("flying", "vigilance")
        chars = token_characteristics("Token Creature \u2014 Angel", "4", "4", colors, keywords)
        self.assertEqual(
            tuple(chars.keys()),
            ("type_line", "power", "toughness", "colors", "keywords"),
        )
        self.assertEqual(chars["type_line"], "Token Creature \u2014 Angel")
        self.assertIs(type(chars["power"]), str)
        self.assertIs(type(chars["toughness"]), str)
        self.assertIs(type(chars["colors"]), list)
        self.assertIs(type(chars["keywords"]), list)
        self.assertIsNot(chars["colors"], colors)
        colors.append("B")
        chars["keywords"].append("haste")
        self.assertEqual(chars["colors"], ["W", "U"])
        self.assertEqual(chars["keywords"], ["flying", "vigilance", "haste"])

    def test_token_characteristics_defaults_and_extras(self):
        chars = token_characteristics(
            "Token Creature \u2014 Fractal",
            "0",
            "0",
            dies_to_zero_toughness_sba=True,
            crew_cost=1,
        )
        self.assertEqual(
            tuple(chars.keys()),
            (
                "type_line",
                "power",
                "toughness",
                "colors",
                "keywords",
                "dies_to_zero_toughness_sba",
                "crew_cost",
            ),
        )
        self.assertEqual(chars["colors"], [])
        self.assertEqual(chars["keywords"], [])
        self.assertTrue(chars["dies_to_zero_toughness_sba"])
        self.assertEqual(chars["crew_cost"], 1)

    def test_token_spec_outer_and_inner_extras_and_order(self):
        spec = token_spec(
            "Soldier",
            "Token Creature \u2014 Soldier",
            "1",
            "1",
            ["W"],
            extra_characteristics={"subtypes": ["Soldier"]},
            controller="A",
        )
        self.assertEqual(tuple(spec.keys()), ("name", "characteristics", "controller"))
        self.assertEqual(
            tuple(spec["characteristics"].keys()),
            ("type_line", "power", "toughness", "colors", "keywords", "subtypes"),
        )
        self.assertEqual(spec["controller"], "A")
        self.assertEqual(spec["characteristics"]["subtypes"], ["Soldier"])


class SchemaVersionTests(unittest.TestCase):
    def test_accepts_exact_int_and_returns_it(self):
        self.assertEqual(require_schema_version(1), 1)
        self.assertEqual(require_schema_version(2, expected=2), 2)

    def test_rejects_bool_subclass_and_wrong_value(self):
        class IntSub(int):
            pass

        for bad in (True, False, IntSub(1), 2, "1", None, 1.0):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError) as ctx:
                    require_schema_version(bad)
                self.assertIn("schema_version", str(ctx.exception))

    def test_custom_label_error_cls_and_message(self):
        with self.assertRaises(_CustomError) as ctx:
            require_schema_version(9, expected=1, label="wire_version", error_cls=_CustomError)
        self.assertEqual(str(ctx.exception), "Unsupported wire_version: 9")
        with self.assertRaises(_CustomError) as ctx2:
            require_schema_version(True, expected=1, error_cls=_CustomError, message="bad ver")
        self.assertEqual(str(ctx2.exception), "bad ver")


class ClosedMappingTests(unittest.TestCase):
    def test_accepts_exact_key_set_and_returns_mapping(self):
        data = {"a": 1, "b": 2}
        self.assertIs(require_closed_mapping(data, ("b", "a")), data)

    def test_rejects_non_mapping_missing_and_extra_keys(self):
        for bad in (None, [("a", 1)], {"a": 1}, {"a": 1, "b": 2, "c": 3}):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError) as ctx:
                    require_closed_mapping(bad, ("a", "b"))
                self.assertEqual(str(ctx.exception), "Expected mapping with keys ['a', 'b']")

    def test_custom_error_cls_and_message(self):
        with self.assertRaises(_CustomError) as ctx:
            require_closed_mapping({"x": 1}, ("a",), error_msg="closed shape", error_cls=_CustomError)
        self.assertEqual(str(ctx.exception), "closed shape")


if __name__ == "__main__":
    unittest.main()
