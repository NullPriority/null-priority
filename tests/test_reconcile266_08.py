from types import SimpleNamespace
from unittest import TestCase

from quorune.cast_timing import (
    CastTimingPermission,
    cast_timing_is_legal,
    type_line_has_card_type,
)


class CastTypeTests(TestCase):
    def test_combined_characteristics_keep_each_half_separate(self):
        line = "Kindred Sorcery — Goblin // Instant — Arcane"
        for term in ("Kindred", "SORCERY", "instant"):
            self.assertTrue(type_line_has_card_type(line, term))
        for term in ("Goblin", "//", "Arcane"):
            self.assertFalse(type_line_has_card_type(line, term))

    def test_only_known_card_types_match(self):
        for line, term in (
            ("Snow Basic Land", "Basic"),
            ("Snow Basic Land", "Snow"),
            ("World Enchantment", "World"),
            ("Ongoing Scheme", "Ongoing"),
            ("Unknown Creature", "Unknown"),
        ):
            with self.subTest(line=line, term=term):
                self.assertFalse(type_line_has_card_type(line, term))
        self.assertTrue(type_line_has_card_type("Ongoing Scheme", "Scheme"))

    def test_compact_separators_preserve_instant_and_land_timing(self):
        state = SimpleNamespace(
            config=SimpleNamespace(strict_timing=True),
            active_player="A", phase="combat", stack=(),
        )
        for dash in ("-", "–", "—"):
            with self.subTest(dash=dash):
                for actor in ("B", "C", "B"):
                    self.assertTrue(cast_timing_is_legal(state, actor, f"Instant{dash}Arcane"))
                    self.assertFalse(cast_timing_is_legal(
                        state, actor, f"Land{dash}Forest", (CastTimingPermission(),)
                    ))
                    self.assertFalse(cast_timing_is_legal(state, actor, f"Creature{dash}Elf"))
