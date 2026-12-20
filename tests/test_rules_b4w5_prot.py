"""CR 702.16i: 'protection from each [set]' expands to separate protection abilities."""
from __future__ import annotations

import unittest

from quorune.ability_fragments import (
    ProtectionQualityKind as Quality,
    ProtectionSpec,
    parse_protection_line,
)
from quorune.protection import (
    ALL_PROTECTION_COLORS,
    ProtectionSource,
    ProtectionVerdict as Verdict,
    expand_protection_set,
    protection_fragments_to_dicts,
    protection_from_each_color_specs,
    protection_from_each_player_specs,
    protection_from_each_verdict,
    protection_verdict,
)


class ProtectionFromEachSetTests(unittest.TestCase):
    def test_expand_protection_set_deduplicates_and_validates(self):
        white = ProtectionSpec(Quality.COLOR, "W")
        artifact = ProtectionSpec(Quality.CARD_TYPE, "artifact")
        self.assertEqual((), expand_protection_set(()))
        self.assertEqual(
            (white, artifact),
            expand_protection_set((white, artifact, white, artifact)),
        )
        with self.assertRaises(TypeError):
            expand_protection_set(("white",))  # type: ignore[arg-type]

    def test_color_set_matches_native_each_color_expansion_and_complement(self):
        native_specs = parse_protection_line("Protection from each color")
        helper_specs = protection_from_each_color_specs()
        self.assertEqual(5, len(helper_specs))
        self.assertEqual(ALL_PROTECTION_COLORS, tuple(spec.quality for spec in helper_specs))
        self.assertEqual(native_specs, helper_specs)

        # Complement set (e.g. excluding W and R leaves U, B, G).
        complement = protection_from_each_color_specs(excluded=("w", "R"))
        self.assertEqual(("U", "B", "G"), tuple(spec.quality for spec in complement))
        self.assertEqual((), protection_from_each_color_specs(excluded="WUBRG"))

        for color in ("W", "R"):
            src = ProtectionSource(colors=frozenset({color}))
            self.assertIs(Verdict.ALLOWED, protection_from_each_verdict(complement, src))
        for color in ("U", "B", "G"):
            src = ProtectionSource(colors=frozenset({color}))
            self.assertIs(Verdict.BLOCKED, protection_from_each_verdict(complement, src))
        colorless = ProtectionSource(colors=frozenset())
        self.assertIs(Verdict.ALLOWED, protection_from_each_verdict(helper_specs, colorless))

    def test_player_set_behaves_as_separate_player_protections(self):
        specs = protection_from_each_player_specs(("B", "C", "D", "B"))
        self.assertEqual(("B", "C", "D"), tuple(spec.quality for spec in specs))
        self.assertTrue(all(spec.quality_kind is Quality.PLAYER and spec.schema_version == 4 for spec in specs))

        generic = ProtectionSource(card_types=frozenset({"instant"}))
        self.assertIs(Verdict.ALLOWED, protection_from_each_verdict(specs, generic, source_player="A"))
        for seat in ("B", "C", "D"):
            self.assertIs(Verdict.BLOCKED, protection_from_each_verdict(specs, generic, source_player=seat))

    def test_mixed_arbitrary_set_and_parity_with_native_verdict(self):
        specs = (
            ProtectionSpec(Quality.COLOR, "G"),
            ProtectionSpec(Quality.CARD_TYPE, "artifact"),
            *parse_protection_line("Protection from Goblins"),
            *parse_protection_line("Protection from snow"),
            ProtectionSpec(Quality.NAME, "Lightning Bolt", schema_version=6),
            ProtectionSpec(Quality.PLAYER, "B", schema_version=4),
        )
        combined = {"keywords": ["Protection"], "ability_fragments": protection_fragments_to_dicts(specs)}
        cases = (
            (ProtectionSource(colors=frozenset({"G"})), "A", Verdict.BLOCKED),
            (ProtectionSource(card_types=frozenset({"artifact"})), "A", Verdict.BLOCKED),
            (ProtectionSource(subtypes=frozenset({"goblin"})), "A", Verdict.BLOCKED),
            (ProtectionSource(supertypes=frozenset({"snow"})), "A", Verdict.BLOCKED),
            (ProtectionSource(name="Lightning Bolt"), "A", Verdict.BLOCKED),
            (ProtectionSource(card_types=frozenset({"sorcery"})), "B", Verdict.BLOCKED),
            (ProtectionSource(colors=frozenset({"U"}), card_types=frozenset({"instant"}), name="Cancel"), "A", Verdict.ALLOWED),
            (ProtectionSource(color_facts_known=False, card_types=frozenset({"instant"}), name="Cancel"), "A", Verdict.UNRESOLVED),
            # BLOCKED from another independent protection ability dominates UNRESOLVED.
            (ProtectionSource(color_facts_known=False, card_types=frozenset({"artifact"}), name="Sol Ring"), "A", Verdict.BLOCKED),
        )
        for src, player, expected in cases:
            with self.subTest(src=src, player=player):
                actual_each = protection_from_each_verdict(specs, src, source_player=player)
                actual_native = protection_verdict(combined, src, source_player=player)
                self.assertIs(expected, actual_each)
                self.assertIs(actual_native, actual_each)

    def test_empty_set_allows_any_source(self):
        src = ProtectionSource(colors=frozenset({"R"}), card_types=frozenset({"instant"}))
        self.assertIs(Verdict.ALLOWED, protection_from_each_verdict((), src, source_player="B"))


if __name__ == "__main__":
    unittest.main()
